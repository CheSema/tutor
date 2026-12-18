"""Review queue, saved sessions, answer feedback and FSRS progress."""

from __future__ import annotations

import json
from collections import Counter, deque
from copy import deepcopy
from dataclasses import asdict, dataclass, field

from vocab_tutor.core.answers import ARTICLE_PROMPT, ARTICLES, LIMIT, SKILL, AnswerTarget, normalized
from vocab_tutor.core.recall import ONE_DAY, confirmed_word_ids, recall_history
from vocab_tutor.decks.catalog import DeckCatalog
from vocab_tutor.languages.english.verbs import EnglishVerb, display_prompt
from vocab_tutor.languages.verbs import VerbFeedback, find_verb, form_labels, verb_language
from vocab_tutor.locales.messages import button, say
from vocab_tutor.storage.cards import ACTIVE_VERB, review_card
from vocab_tutor.storage.store import _iso, _now

RECALL_INDICATORS = "○◔◑◕●"


@dataclass
class Session:
    queue: deque[int]
    shown: int = 0
    paused: bool = False
    seen: set[int] = field(default_factory=set)
    counts: Counter[str] = field(default_factory=Counter)
    verbs: bool = False
    numeric: bool = False
    collection: tuple[str, str] | None = None
    correction: AnswerTarget | None = None
    article_word: str | None = None


class Review:
    def __init__(self, decks: DeckCatalog):
        self.decks = decks
        self.conn = decks.conn
        self.user_id = decks.user_id
        self.store = decks.store
        row = self.conn.execute(
            "SELECT state FROM pilot_sessions WHERE user_id = ?", (self.user_id,),
        ).fetchone()
        self.session = None
        if row:
            state = json.loads(row["state"])
            correction = state.get("correction")
            target = None
            if correction is not None:
                target = AnswerTarget(**correction, variants=tuple(state.get("correction_variants", ())))
            self.session = Session(
                queue=deque(state["queue"]), shown=state["shown"], paused=state["paused"],
                seen=set(state["seen"]), counts=Counter(state["counts"]),
                verbs=state.get("verbs", False), numeric=state.get("numeric", False),
                collection=tuple(state["collection"]) if state.get("collection") else None,
                correction=target, article_word=state.get("article_word"),
            )

    def _save_session(self, session: Session | None) -> None:
        if session is None:
            self.conn.execute("DELETE FROM pilot_sessions WHERE user_id = ?", (self.user_id,))
            return
        state = {
            "queue": list(session.queue), "shown": session.shown, "paused": session.paused,
            "seen": sorted(session.seen), "counts": dict(session.counts),
            "verbs": session.verbs, "numeric": session.numeric, "collection": session.collection,
        }
        if session.article_word is not None:
            state["article_word"] = session.article_word
        if session.correction is not None:
            correction = asdict(session.correction)
            variants = correction.pop("variants")
            state["correction"] = correction
            if variants:
                state["correction_variants"] = variants
        self.conn.execute(
            """INSERT INTO pilot_sessions (user_id, state) VALUES (?, ?)
               ON CONFLICT (user_id) DO UPDATE SET state = excluded.state""",
            (self.user_id, json.dumps(state)),
        )

    def _set_session(self, session: Session | None) -> None:
        with self.conn:
            self._save_session(session)
        self.session = session

    def verb_progress(self) -> str:
        language = self.decks.study_language
        stored_language = verb_language(language)
        rows = self.conn.execute(
            f"""SELECT v.form, v.word_id FROM pilot_verb_forms v
                JOIN words w ON w.id = v.word_id WHERE w.user_id = ? AND w.language = ?
                AND {ACTIVE_VERB}""",
            (self.user_id, stored_language),
        ).fetchall()
        if not rows:
            return ""
        confirmed = confirmed_word_ids(self.conn, self.user_id, stored_language)
        due = {row["word_id"] for row in self._available(verbs_only=True) if row["reps"] > 0}
        lines = [say(language, "Verbs · confirmed on spaced reviews")]
        for form, label in form_labels(language).items():
            cards = {row["word_id"] for row in rows if row["form"] == form}
            if cards:
                lines.append(say(language, "{label}: {confirmed}/{total} · {due} due", label=say(language, label),
                                 confirmed=len(cards & confirmed), total=len(cards), due=len(cards & due)))
        return "\n".join(lines)

    def _available(self, collection: tuple[str, str] | None = None, *,
                   verbs_only: bool = False, due_only: bool = True, limit: int = -1):
        source, unit = collection if collection else (None, None)
        cutoff = _iso(_now()) if due_only else None
        language = self.decks.study_language
        forms = verb_language(language)
        return self.conn.execute(
            f"""SELECT f.word_id, f.reps, w.language FROM fsrs_cards f
                JOIN words w ON w.id = f.word_id
                LEFT JOIN pilot_verb_forms v ON v.word_id = w.id
                WHERE w.user_id = :user_id AND w.language IN (:words, :forms)
                  AND (w.language = :language OR v.word_id IS NOT NULL)
                  AND f.direction = :skill AND (:cutoff IS NULL OR f.due_at <= :cutoff)
                  AND (
                      EXISTS (SELECT 1 FROM pilot_sources p WHERE p.word_id = w.id
                              AND (:source IS NULL OR (p.source = :source AND p.unit = :unit)))
                      OR (:source IS NULL AND v.word_id IS NOT NULL AND {ACTIVE_VERB})
                  )
                ORDER BY f.reps = 0, f.lapses DESC, f.due_at, f.word_id
                LIMIT :limit""",
            {"user_id": self.user_id, "words": forms if verbs_only else language, "forms": forms,
             "language": language, "skill": SKILL, "cutoff": cutoff, "source": source, "unit": unit, "limit": limit},
        ).fetchall()

    def start(self, collection: tuple[str, str] | None = None, *, verbs: bool = False) -> str:
        if self.session is not None:
            resumed = deepcopy(self.session)
            resumed.paused = False
            self._set_session(resumed)
            return self.question()
        if collection is None:
            self.decks.seed_verbs(self.decks.study_language)
        rows = self._available(collection, verbs_only=verbs, limit=LIMIT)
        queue = [row["word_id"] for row in rows]
        if not queue:
            template = "No verb forms due. Come back later." if verbs else "No cards due. Come back later."
            return say(self.decks.study_language, template)
        numeric = bool(collection and collection[0] == "Numbers")
        self._set_session(Session(deque(queue), verbs=verbs, numeric=numeric, collection=collection))
        return self.question()

    def question(self) -> str:
        session = self.session
        if session is None or session.paused:
            template = "Choose Resume to continue." if session else "Choose Review or a chapter."
            return say(self.decks.study_language, template)
        if session.correction is not None:
            return self._correction_prompt(session.correction)
        if session.article_word is not None:
            return ARTICLE_PROMPT
        card = review_card(self.conn, session.queue[0], session.collection, numeric=session.numeric)
        prompt = card["prompt"]
        if card["language"] == "en-verbs":
            prompt = display_prompt(prompt)
        return f"{session.shown + 1}/{LIMIT} · {prompt}"

    def pause(self) -> str:
        if self.session is None:
            return self.question()
        paused = deepcopy(self.session)
        paused.paused = True
        self._set_session(paused)
        return say(self.decks.study_language, "Paused. Choose Resume to continue.")

    def stop(self) -> str:
        session = self.session
        self._set_session(None)
        if session is not None and session.shown:
            return self._round_summary(session)
        return say(self.decks.study_language, "Session ended. Reviewed answers were saved.")

    def answer(self, text: str | None) -> str:
        reply = self.review_answer(text)
        return reply.plain_text() if isinstance(reply, VerbFeedback) else reply

    def _correction_prompt(self, target: AnswerTarget) -> str:
        return say(self.decks.study_language, "Type this answer to continue: {answer}", answer=target.text)

    def _practice_correction(self, session: Session, target: AnswerTarget, text: str | None) -> str:
        if text is None or not normalized(text) or not target.matches(text):
            return self._correction_prompt(target)
        next_session = deepcopy(session)
        next_session.correction = None
        self._set_session(next_session if next_session.queue else None)
        continuation = self.question() if next_session.queue else self._round_summary(next_session)
        return f"{say(self.decks.study_language, '✓ Practice complete.')}\n\n{continuation}"

    def review_answer(self, text: str | None) -> str | VerbFeedback:
        session = self.session
        if session is None or session.paused:
            return self.question()
        if text is not None and text.strip().casefold() == "dnk":
            text = None
        if session.correction is not None:
            return self._practice_correction(session, session.correction, text)
        language = self.decks.study_language
        answer = normalized(text) if text is not None else None
        if answer == "":
            return say(language, "Type the answer or choose Don't know.") + "\n" + self.question()
        if session.article_word is not None and answer in ARTICLES:
            text = f"{answer} {session.article_word}"
            answer = text
        word_id = session.queue[0]
        card = review_card(self.conn, word_id, session.collection, numeric=session.numeric)
        card_language = card["language"]
        is_verb = card_language == verb_language(language)
        target_answer, form = card["answer"], card["form"]
        variants = tuple(json.loads(card["variants"])) if card["variants"] else ()
        target = AnswerTarget(target_answer, card_language, form, variants)
        if text is None:
            outcome, feedback = "revealed", say(language, "Answer: {answer}.", answer=target_answer)
        elif is_verb or card_language == "en":
            if target.matches(text):
                outcome, feedback = "correct", say(language, "✓ Correct.")
            else:
                outcome, feedback = "incorrect", say(language, "Answer: {answer}.", answer=target_answer)
        else:
            outcome, feedback = target.grade_dutch(text)
            if outcome == "missing_article":
                pending = deepcopy(session)
                pending.article_word = answer
                self._set_session(pending)
                return self.question()
        grade = "good" if outcome == "correct" else "again"
        event = f"pilot:{outcome}"
        scored = word_id not in session.seen
        session = deepcopy(session)
        session.article_word = None
        session.queue.popleft()
        session.shown += 1
        session.seen.add(word_id)
        if scored:
            session.counts[outcome] += 1

        entry = None
        if is_verb and grade == "again":
            lemma = card["key"].partition(":")[0]
            entry = find_verb(self.conn, self.user_id, language, lemma)
            if entry is not None:
                if session.queue:
                    revealed_ids = {row["id"] for row in self.conn.execute(
                        "SELECT id FROM words WHERE user_id = ? AND language = ? AND term LIKE ?",
                        (self.user_id, card_language, f"{lemma}:%"),
                    )}
                    session.queue = deque(card_id for card_id in session.queue if card_id not in revealed_ids)

        if grade == "again" and normalized(target.text):
            session.correction = target
        next_session = session if session.queue or session.correction is not None else None
        with self.conn:
            if scored:
                floor = ONE_DAY if grade == "good" else None
                self.store.record_review(
                    word_id, grade, event, text, direction=SKILL, commit=False,
                    minimum_interval=floor,
                )
            else:
                self.store.log_practice(word_id, grade, event, text, commit=False)
            recall = recall_history(self.conn, self.user_id, card_language, word_id).get(word_id)
            self._save_session(next_session)
        self.session = next_session
        successful_reviews = recall.successful_reviews if recall else 0
        level = min(successful_reviews, len(RECALL_INDICATORS) - 1)
        feedback = f"{feedback}  {RECALL_INDICATORS[level]}"
        continuation = self.question() if next_session else self._round_summary(session)
        if form == "perfect" and outcome == "incorrect":
            auxiliary = "zijn" if target_answer.startswith("ben ") else "hebben"
            continuation = f"This sentence uses {auxiliary}.\n\n{continuation}"
        if entry is not None:
            if isinstance(entry, EnglishVerb) and outcome == "incorrect":
                feedback += "\n" + entry.explain_error(form, text, target_answer)
            return VerbFeedback(feedback, entry, continuation, more_tenses_id=word_id if language == "nl" else None)
        if not is_verb and card["example"]:
            feedback += "\n" + say(language, "Example · {example}", example=card["example"])
        return f"{feedback}\n\n{continuation}"

    def _round_summary(self, session: Session) -> str:
        language = self.decks.study_language
        articles = session.counts["missing_article"] + session.counts["wrong_article"]
        mistakes = say(language, "Errors: {count}", count=session.counts["incorrect"] + articles)
        if articles:
            mistakes += " · " + say(language, "Article errors: {count}", count=articles)

        cards = self._available(session.collection, verbs_only=session.verbs, due_only=False)
        languages = {card["language"] for card in cards}
        confirmed = set()
        for stored_language in languages:
            confirmed.update(confirmed_word_ids(self.conn, self.user_id, stored_language))
        remaining = sum(card["word_id"] not in confirmed for card in cards)
        if languages == {verb_language(language)} or session.verbs:
            remaining_label = "Verb forms still to learn: {remaining} of {total}"
        elif languages == {language}:
            remaining_label = "Words still to learn: {remaining} of {total}"
        else:
            remaining_label = "Cards still to learn: {remaining} of {total}"
        mode = "Chapters & lessons" if session.collection else "Verbs" if session.verbs else "Review"
        return "\n".join((
            say(language, "Session complete · {count} attempts", count=session.shown),
            say(language, "First-try correct: {correct} · {mistakes} · Didn't know: {revealed}",
                correct=session.counts["correct"], mistakes=mistakes, revealed=session.counts["revealed"]),
            say(language, remaining_label, remaining=remaining, total=len(cards)),
            say(language, "Choose {mode} for another round.", mode=button(language, mode)),
        ))

    def progress(self) -> str:
        language = self.decks.study_language
        available = [row for row in self._available() if row["language"] == language]
        due = sum(row["reps"] > 0 for row in available)
        rows = self.conn.execute(
            """SELECT r.exercise_type, COUNT(*) AS n FROM review_log r
               JOIN words w ON w.id = r.word_id WHERE w.user_id = ? AND w.language = ?
                 AND r.direction = ? AND r.exercise_type LIKE 'pilot:%'
               GROUP BY r.exercise_type""",
            (self.user_id, language, SKILL),
        )
        counts = {r["exercise_type"]: r["n"] for r in rows}
        if language == "en":
            mistakes = say(language, "Errors: {count}", count=counts.get("pilot:incorrect", 0))
        else:
            article_errors = counts.get("pilot:missing_article", 0) + counts.get("pilot:wrong_article", 0)
            mistakes = say(language, "Article errors: {count}", count=article_errors)
        words = "\n".join((
            say(language, "Due for review: {due} · New words: {new}", due=due, new=len(available) - due),
            say(language, "Confirmed words: {count}", count=len(confirmed_word_ids(self.conn, self.user_id, language))),
            say(language, "Scheduled attempts: {count} · {mistakes}", count=sum(counts.values()), mistakes=mistakes),
        ))
        verbs = self.verb_progress()
        return f"{words}\n\n{verbs}" if verbs else words
