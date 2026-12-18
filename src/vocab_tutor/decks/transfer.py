"""Portable deck contents, independent of learner IDs and scheduling history."""

import json
from dataclasses import dataclass

from vocab_tutor.core.text import normalized
from vocab_tutor.decks.editor import SavedDeckEditor
from vocab_tutor.decks.formats import GenerationError, clean, validate_deck
from vocab_tutor.languages.verbs import form_labels, starter_verbs, verb_language
from vocab_tutor.storage.cards import review_card

LIMIT = 1024 * 1024
INVALID = "Use Tutor JSON or one prompt | answer per line, up to 1000 cards and 1 MiB."


@dataclass(frozen=True)
class DeckFile:
    data: bytes


def export(profile, collection):
    language = profile.study_language
    cards = []
    for row in SavedDeckEditor(profile).cards(collection):
        card = {k: row[k] for k in ("prompt", "answer", "variants") if k in row}
        full = review_card(profile.conn, row["id"], collection)
        if full["form"]:
            lemma = row["key"].partition(":")[0]
            card.update(lemma=lemma, form=full["form"])
            entry = profile.conn.execute(
                "SELECT entry FROM pilot_verb_entries WHERE user_id=? AND language=? AND lemma=?",
                (profile.user_id, language, lemma),
            ).fetchone()
            if entry:
                # Per-set example sentences are in the prompt. Exclude unrelated entry metadata.
                card["verb"] = validate_deck({"name": "Export", "cards": [json.loads(entry[0])]},
                                             language)["cards"][0]
        elif full["example"]:
            card["example"] = full["example"]
        cards.append(card)
    payload = dict(format="tutor-1", language=language, name=collection[1], cards=cards)
    data = json.dumps(payload, ensure_ascii=False).encode()
    parse(data, language)
    return DeckFile(data)


def lines(text):
    rows = [line.strip() for line in text.splitlines() if line.strip()]
    header = rows[0].casefold().split("\t")
    if header[:2] == ["term", "prompt"]:
        return [dict(zip(("answer", "prompt"), row.split("\t")[:2], strict=True)) for row in rows[1:]]
    if header == ["prompt", "answer"]:
        rows.pop(0)
    return [dict(zip(("prompt", "answer"), row.split("\t" if "\t" in row else "|"), strict=True))
            for row in rows]


def checked(item, language):
    if not isinstance(item, dict):
        raise ValueError
    prompt = item["prompt"]
    if not isinstance(prompt, str) or len(prompt) > 500:
        raise ValueError
    prompt = "\n".join(clean(line, 500) for line in prompt.split("\n"))
    answer = clean(item["answer"], 180)
    variants = item.get("variants", [])
    if not isinstance(variants, list) or len(variants) > 32 or not normalized(answer):
        raise ValueError
    card = dict(id=None, key=answer, language=language, prompt=prompt, answer=answer,
                variants=[clean(v, 180) for v in variants])
    if "example" in item:
        card["example"] = clean(item["example"], 500)
    if "form" in item:
        lemma, form = clean(item["lemma"], 64), item["form"]
        if form not in form_labels(language):
            raise ValueError
        if lemma in starter_verbs(language):
            entry = {"answer": lemma}
        else:
            entry = validate_deck({"name": "Import", "cards": [item["verb"]]}, language)["cards"][0]
            if entry["answer"] != lemma:
                raise ValueError
        card.update(verb=entry, language=verb_language(language), key=f"{lemma}:{form}")
    return card


def parse(data, language):
    if len(data) > LIMIT:
        raise GenerationError(INVALID)
    try:
        text = data.decode("utf-8-sig").strip()
        if text.startswith("{"):
            doc = json.loads(text)
            if doc["format"] != "tutor-1" or doc["language"] != language:
                raise GenerationError("Check the course and Tutor file version.")
            rows = doc["cards"]
        else:
            rows = lines(text)
        if not isinstance(rows, list) or not 1 <= len(rows) <= 1000:
            raise ValueError
        cards = [checked(row, language) for row in rows]
        json.dumps(cards, ensure_ascii=False).encode()
        return cards
    except (ValueError, KeyError, TypeError, IndexError, RecursionError, AttributeError) as exc:
        raise GenerationError(INVALID) from exc


def identity(card):
    key = card["key"] if card["language"].endswith("-verbs") else card["answer"]
    return card["language"], normalized(key)
