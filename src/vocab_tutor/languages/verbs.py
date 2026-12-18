"""Shared verb exercises and feedback for both courses."""

import json
from dataclasses import dataclass
from html import escape

from vocab_tutor.languages.dutch.verbs import FORM_LABELS, VERBS_BY_LEMMA, Verb, english_gloss_forms
from vocab_tutor.languages.english import verbs as english_verbs

VERB_DECK_SOURCE = "AI verb decks"


@dataclass(frozen=True)
class VerbFeedback:
    answer: str
    verb: Verb | english_verbs.EnglishVerb
    continuation: str
    more_tenses_id: int | None = None

    def card_text(self, *, html: bool = False) -> str:
        answer = escape(self.answer) if html else self.answer
        return f"{answer}\n\n{self.verb.card(html=html)}"

    def plain_text(self) -> str:
        return f"{self.card_text()}\n\n{self.continuation}"


def verb_language(language):
    return f"{language}-verbs"


def form_labels(language):
    return english_verbs.FORM_LABELS if language == "en" else FORM_LABELS


def starter_verbs(language):
    return english_verbs.VERBS if language == "en" else VERBS_BY_LEMMA


def verb_from_entry(language, entry):
    lemma, gloss = entry["answer"], entry["prompt"]
    if language == "en":
        return english_verbs.EnglishVerb(
            lemma, gloss, entry["present"], entry["past"], entry["participle"], entry["ing"],
        )
    auxiliary = {"zijn": "ben", "hebben": "heb"}[entry["auxiliary"]]
    return Verb(
        lemma, gloss, ("hij ___", entry["present_hij"]), ("ik ___", entry["past"]),
        ("ik ___ ___", f"{auxiliary} {entry['participle']}"),
        entry["present_ik"], entry["past_plural"], entry["present_jij"],
        english_gloss_forms(gloss, entry.get("english_forms")),
    )


def find_verb(conn, user_id, language, lemma):
    starter = starter_verbs(language).get(lemma)
    if starter is not None:
        return starter
    row = conn.execute(
        "SELECT entry FROM pilot_verb_entries WHERE user_id = ? AND language = ? AND lemma = ?",
        (user_id, language, lemma),
    ).fetchone()
    return verb_from_entry(language, json.loads(row[0])) if row else None


def dutch_verb_for_card(conn, user_id: int, word_id: int) -> Verb | None:
    row = conn.execute(
        "SELECT term FROM words WHERE id = ? AND user_id = ? AND language = 'nl-verbs'",
        (word_id, user_id),
    ).fetchone()
    return find_verb(conn, user_id, "nl", row[0].partition(":")[0]) if row else None


def exercise_cards(language, verbs):
    """Keep stable keys and mix forms from the first session."""
    forms = tuple(form_labels(language))
    for offset in range(len(forms)):
        for index, verb in enumerate(verbs):
            form = forms[(index + offset) % len(forms)]
            question, answer = verb.exercise(form)
            yield f"{verb.lemma}:{form}", form, question, answer
