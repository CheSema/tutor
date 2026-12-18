"""Short, ungraded practice selected from each learner's recent attempts."""

import json
import re
from collections import Counter, deque
from datetime import UTC, datetime, timedelta

from vocab_tutor.core.answers import AnswerTarget
from vocab_tutor.core.session import Session
from vocab_tutor.core.text import normalized
from vocab_tutor.languages.english.verbs import display_prompt
from vocab_tutor.languages.verbs import find_verb
from vocab_tutor.locales.messages import say
from vocab_tutor.storage.cards import review_card
from vocab_tutor.storage.learning import attempts, claim_hint, hints_enabled


def challenges(review, now=None):
    active = {r["word_id"] for r in review._available(due_only=False)}
    misses, latest, resolved = Counter(), {}, set()
    for row in attempts(review, now=now):
        key = row["word_id"]
        if key not in active:
            continue
        if row["grade"] >= 2:
            resolved.add(key)
        else:
            misses[key] += 1
            if key not in latest or "article" in row["exercise_type"] or not row["is_practice"]:
                latest[key] = row
            resolved.discard(key)
    ranked = sorted(misses, key=lambda k: (misses[k], latest[k]["reviewed_at"]), reverse=True)
    return [(key, misses[key], latest[key], key in resolved) for key in ranked]


def source_card(review, key, row):
    collection = (row["source"], row["unit"]) if row["source"] else None
    return review_card(review.conn, key, collection)


def verb_gap(review, card):
    language = review.decks.study_language
    lemma = card["key"].partition(":")[0]
    entry = find_verb(review.conn, review.user_id, language, lemma)
    if entry is None:
        return None
    forms = ("infinitive", "past", "participle" if language == "en" else "perfect")
    if card["form"] not in forms:
        return None
    values = [entry.exercise(form)[1] for form in forms]
    index = forms.index(card["form"])
    answer = normalized(card["answer"])
    if normalized(values[index]) != answer:
        return None
    values = ["___" if normalized(item) == answer else item for item in values]
    label = ("V1 → V2 → V3" if language == "en" else "Infinitive → Past → Perfect")
    return f"{label} · {index+1}/3\n" + " → ".join(values)


def exercise(review, card, event, focused):
    prompt, answer, form = card["prompt"], card["answer"], card["form"]
    language = review.decks.study_language
    if card["language"] == "en-verbs":
        prompt = display_prompt(prompt)
    variants = json.loads(card["variants"]) if card["variants"] else []
    if focused:
        article, _, noun = answer.partition(" ")
        if language == "nl" and not form and noun and article in ("de", "het") and "article" in event:
            prompt = f"de / het · ___ {noun} ({prompt})"
            variants = [article]
        elif form:
            gap = verb_gap(review, card)
            if gap:
                prompt = gap + "\n" + prompt
        else:
            example = card["example"] or ""
            gap = re.sub(r"(?<!\w)" + re.escape(answer) + r"(?!\w)", "___", example, flags=re.I)
            if gap != example:
                prompt += "\n" + gap
            elif len(answer) > 2:
                hint = answer[:1] + re.sub(r"\w", "·", answer[1:])
                prompt += "\n" + say(language, "Spelling · {hint}", hint=hint)
    return dict(prompt=prompt, text=answer, language=card["language"], form=form, variants=variants)


def build_round(review, mode):
    tasks = {}
    lemmas = set()
    for key, count, row, resolved in challenges(review):
        if resolved and (mode == "mistakes" or count < 2):
            continue
        card = source_card(review, key, row)
        if card["form"]:
            lemma = card["key"].partition(":")[0]
            if lemma in lemmas:
                continue
            lemmas.add(lemma)
        tasks[str(key)] = exercise(review, card, row["exercise_type"], mode == "focus")
        if len(tasks) == (5 if mode == "focus" else 10):
            break
    if tasks:
        return Session(deque(map(int, tasks)), mode=mode, tasks=tasks)
    return None


def practice_target(task):
    return AnswerTarget(task["text"], task["language"], task["form"], tuple(task["variants"]))


def reminder(profile):
    if not hints_enabled(profile):
        return ""
    due = sum(r["reps"] > 0 for r in profile.review._available())
    if due < 5 or not claim_hint(profile, datetime.now(UTC)):
        return ""
    return "\n\n" + say(profile.study_language, "Ready to revisit · {n}. Choose Review whenever you like. /hints", n=due)


def timestamp(value):
    date = datetime.fromisoformat(value)
    return date if date.tzinfo else date.replace(tzinfo=UTC)


def statistics(review, now=None):
    now = now or datetime.now(UTC)
    language = review.decks.study_language
    def tr(template, **kwargs):
        return say(language, template, **kwargs)

    week = timedelta(days=7)
    periods = [[], []]
    daily = Counter()
    for row in attempts(review, 14, now):
        if row["is_practice"]:
            continue
        age = now - timestamp(row["reviewed_at"])
        periods[int(age >= week)].append(row["grade"] >= 2)
        daily[min(age.days, 13)] += 1

    def accuracy(values):
        if not values:
            return "—"
        return f"{sum(values)}/{len(values)} ({sum(values)/len(values):.0%})"

    studied = [timestamp(row["due_at"]) for row in review._available(due_only=False) if row["reps"]]
    due = sum(date <= now for date in studied)
    tomorrow = sum(now < date <= now + timedelta(days=1) for date in studied)
    later = sum(now + timedelta(days=1) < date <= now + week for date in studied)
    lines = [
        tr("First attempts · words and verbs"),
        tr("Last 7 days · {value}", value=accuracy(periods[0])),
        tr("Previous 7 days · {value}", value=accuracy(periods[1])),
        tr("Answers per day · oldest first"),
        "  ".join(str(daily[i]) for i in reversed(range(7))),
        "",
        tr("Review forecast · studied cards"),
        tr("Now {due} · next 24 h {tomorrow} · days 2–7 {later}", due=due, tomorrow=tomorrow, later=later),
    ]
    difficult = challenges(review, now)
    if difficult and review.session is None:
        lines.extend(("", tr("Most missed · 30 days, including practice")))
        for key, count, row, _ in difficult[:5]:
            card = source_card(review, key, row)
            lines.append(f"• {card['answer'][:64]} × {count}")
    return "\n".join(lines)
