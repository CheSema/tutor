"""Starter verb exercises from Nederlands in gang (ISBN 9789046905609)."""

import json
import re
from dataclasses import dataclass
from html import escape

from vocab_tutor.core.answers import normalized
from vocab_tutor.languages.english import verbs as english_verbs
from vocab_tutor.languages.tables import verb_table

VERB_DECK_SOURCE = "AI verb decks"

FORM_LABELS = {
    "infinitive": "Infinitive",
    "present": "Present",
    "past": "Simple past",
    "perfect": "Perfect",
}

VERB_SCHEMA = """
CREATE TABLE IF NOT EXISTS pilot_verb_forms (
    word_id INTEGER PRIMARY KEY REFERENCES words(id) ON DELETE CASCADE,
    form TEXT NOT NULL,
    answer TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS pilot_verb_entries (
    user_id INTEGER NOT NULL,
    language TEXT NOT NULL,
    lemma TEXT NOT NULL,
    entry TEXT NOT NULL,
    PRIMARY KEY (user_id, language, lemma)
);
"""


@dataclass(frozen=True)
class Verb:
    lemma: str
    english: str
    present: tuple[str, str]
    past: tuple[str, str]
    perfect: tuple[str, str]
    present_ik: str
    past_plural: str
    present_jij: str | None = None
    english_forms: tuple[str, str, str] | None = None

    def present_forms(self):
        third_person = self.present[1]
        return self.present_ik, self.present_jij or third_person, third_person, self.lemma

    def past_forms(self):
        singular = self.past[1]
        return singular, singular, singular, self.past_plural

    def card(self, *, html: bool = False) -> str:
        return conjugation_card(self, html=html)

    def exercise(self, form):
        if form == "infinitive":
            return self.english, self.lemma
        context, answer = getattr(self, form)
        question = f"{self.lemma} ({self.english}) · {FORM_LABELS[form]}\n{context}"
        if form == "perfect":
            question += "\nType both missing words."
        return question, answer


# Frequent irregular verbs, pp. 281–282, plus the regular werken from ch. 9, p. 128.
# The sentences are written for this deck. Their subjects and time cues fix the form.
VERBS = (
    Verb("gaan", "to go",
         ("Hij ___ elke dag naar huis.", "gaat"),
         ("Gisteren ___ ik naar huis.", "ging"),
         ("Ik ___ gisteren naar huis ___.", "ben gegaan"), "ga", "gingen"),
    Verb("komen", "to come",
         ("Zij ___ altijd op tijd. (she)", "komt"),
         ("Gisteren ___ hij te laat.", "kwam"),
         ("Ik ___ vandaag met de trein ___.", "ben gekomen"), "kom", "kwamen"),
    Verb("zijn", "to be",
         ("Hij ___ nu thuis.", "is"),
         ("Gisteren ___ ik ziek.", "was"),
         ("Ik ___ daar al eens ___.", "ben geweest"), "ben", "waren", "bent"),
    Verb("hebben", "to have",
         ("Zij ___ een fiets. (she)", "heeft"),
         ("Vorig jaar ___ ik een auto.", "had"),
         ("Ik ___ gisteren vrij ___.", "heb gehad"), "heb", "hadden", "hebt"),
    Verb("doen", "to do",
         ("Hij ___ elke dag zijn huiswerk.", "doet"),
         ("Gisteren ___ ik de boodschappen.", "deed"),
         ("Ik ___ mijn huiswerk al ___.", "heb gedaan"), "doe", "deden"),
    Verb("zien", "to see",
         ("Zij ___ de dokter elke week. (she)", "ziet"),
         ("Gisteren ___ ik mijn buurman.", "zag"),
         ("Ik ___ die film al ___.", "heb gezien"), "zie", "zagen"),
    Verb("eten", "to eat",
         ("Hij ___ elke ochtend brood.", "eet"),
         ("Gisteren ___ ik soep.", "at"),
         ("Ik ___ vandaag al een appel ___.", "heb gegeten"), "eet", "aten"),
    Verb("drinken", "to drink",
         ("Zij ___ elke ochtend koffie. (she)", "drinkt"),
         ("Gisteren ___ hij veel water.", "dronk"),
         ("Ik ___ net koffie ___.", "heb gedronken"), "drink", "dronken"),
    Verb("lezen", "to read",
         ("Hij ___ iedere avond een boek.", "leest"),
         ("Vorig jaar ___ ik veel boeken.", "las"),
         ("Ik ___ dit boek al ___.", "heb gelezen"), "lees", "lazen"),
    Verb("schrijven", "to write",
         ("Zij ___ elke dag in haar dagboek. (she)", "schrijft"),
         ("Gisteren ___ ik een brief.", "schreef"),
         ("Ik ___ gisteren een brief ___.", "heb geschreven"), "schrijf", "schreven"),
    Verb("nemen", "to take",
         ("Hij ___ iedere ochtend de bus.", "neemt"),
         ("Gisteren ___ ik de trein.", "nam"),
         ("Ik ___ vanochtend de bus ___.", "heb genomen"), "neem", "namen"),
    Verb("werken", "to work",
         ("Zij ___ elke dag thuis. (she)", "werkt"),
         ("Vorig jaar ___ ik in Utrecht.", "werkte"),
         ("Ik ___ gisteren thuis ___.", "heb gewerkt"), "werk", "werkten"),
)

VERBS_BY_LEMMA = {verb.lemma: verb for verb in VERBS}
SUBJECTS = ("ik", "jij/u", "hij/zij/het", "wij/jullie/zij")
FUTURE = ("zal", "zult", "zal", "zullen")
FUTURE_IN_PAST = ("zou", "zou", "zou", "zouden")


def perfect_parts(verb: Verb) -> tuple[Verb, str]:
    first_person_aux, participle = verb.perfect[1].split(maxsplit=1)
    return VERBS_BY_LEMMA[{"ben": "zijn", "heb": "hebben"}[first_person_aux]], participle


def _tense_table(labels, first, second, *, html: bool = False) -> str:
    rows = (("", *labels), *zip(SUBJECTS, first, second, strict=True))
    # Keep Telegram from wrapping across columns on narrow screens.
    return verb_table(rows, (14, 11, 11), html=html, gap=" ", break_long_words=True)


def _with_suffix(forms, suffix):
    return [f"{form} {suffix}" for form in forms]


def english_gloss_forms(gloss, supplied=None):
    base = normalized(gloss).removeprefix("to ")
    if base == "write":
        return "write", "wrote", "written"
    known = english_verbs.VERBS.get(base)
    if known:
        return known.lemma, "was / were" if base == "be" else known.past, known.participle
    if isinstance(supplied, dict):
        values = tuple(supplied.get(field) for field in ("base", "past", "participle"))
        if all(isinstance(value, str) and 0 < len(value) <= 64 for value in values):
            forms = tuple(normalized(value) for value in values)
            glosses = {
                normalized(part).removeprefix("to ")
                for part in re.split(r"[/;,]", re.sub(r"\([^)]*\)", "", gloss))
            }
            if forms[0] in glosses and all(re.fullmatch(r"[a-z]+(?:[ -][a-z]+)*", form) for form in forms):
                return forms
    return None


def conjugation_card(verb: Verb, *, html: bool = False) -> str:
    aux, participle = perfect_parts(verb)
    title = f"{verb.lemma} — {verb.english}"
    sections = [f"<b>{escape(title)}</b>" if html else title]
    english = verb.english_forms or english_gloss_forms(verb.english)
    if english:
        sections.append("English forms\n" + verb_table((("V1", "V2", "V3"), english), (12, 12, 12), html=html))
    sections.extend((
        _tense_table(("Present", "Simple past"), verb.present_forms(), verb.past_forms(), html=html),
        _tense_table(("Perfect", "Past perfect"), _with_suffix(aux.present_forms(), participle),
                     _with_suffix(aux.past_forms(), participle), html=html),
    ))
    return "\n\n".join(sections)


def additional_tenses(verb: Verb, *, html: bool = False) -> str:
    aux, participle = perfect_parts(verb)
    perfect_infinitive = f"{participle} {aux.lemma}"
    return "\n\n".join((
        _tense_table(("Future", "Future perfect"), _with_suffix(FUTURE, verb.lemma),
                     _with_suffix(FUTURE, perfect_infinitive), html=html),
        _tense_table(("Conditional", "Conditional perfect"), _with_suffix(FUTURE_IN_PAST, verb.lemma),
                     _with_suffix(FUTURE_IN_PAST, perfect_infinitive), html=html),
    ))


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
