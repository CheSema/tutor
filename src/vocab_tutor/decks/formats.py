"""Deck schemas and validation shared by generation and local editing."""

import re

from vocab_tutor.core.text import normalized
from vocab_tutor.decks.examples import validate_word_example
from vocab_tutor.languages.dutch.verbs import english_gloss_forms
from vocab_tutor.languages.verbs import form_labels, verb_from_entry
from vocab_tutor.locales.messages import say

TEXT_SCHEMA = {"type": "string"}
CARD_SCHEMA = {
    "type": "object", "additionalProperties": False,
    "properties": {"prompt": TEXT_SCHEMA, "answer": TEXT_SCHEMA},
    "required": ["prompt", "answer"],
}
WORD_CARD_SCHEMA = {
    **CARD_SCHEMA,
    "properties": {**CARD_SCHEMA["properties"], "example": {"type": ["string", "null"]}},
    "required": [*CARD_SCHEMA["required"], "example"],
}
DECK_SCHEMA = {
    "type": "object", "additionalProperties": False,
    "properties": {"name": TEXT_SCHEMA, "cards": {"type": "array", "items": WORD_CARD_SCHEMA}},
    "required": ["name", "cards"],
}
VERB_FIELDS = {
    "nl": ("present_ik", "present_jij", "present_hij", "past", "past_plural", "auxiliary", "participle"),
    "en": ("present", "past", "participle", "ing"),
}
VERB_FORM = re.compile(r"[a-zà-öø-ÿ]+(?:[ -][a-zà-öø-ÿ]+)*")


INDEX_SCHEMA = {"type": "integer"}
EDIT_SCHEMA = {
    "type": "object", "additionalProperties": False,
    "properties": {
        "name": {"type": ["string", "null"]},
        "keep_first": {"type": ["integer", "null"]},
        "remove": {"type": "array", "items": INDEX_SCHEMA},
        "replace": {"type": "array", "items": {
            "type": "object", "additionalProperties": False,
            "properties": {"index": INDEX_SCHEMA, **WORD_CARD_SCHEMA["properties"]},
            "required": ["index", *WORD_CARD_SCHEMA["required"]],
        }},
        "add": {"type": "array", "items": WORD_CARD_SCHEMA},
    },
    "required": ["name", "keep_first", "remove", "replace", "add"],
}
COPY_SCHEMA = {
    "type": "object", "additionalProperties": False,
    "properties": {"set": INDEX_SCHEMA, "condition": {"type": ["string", "null"]}},
    "required": ["set", "condition"],
}
SELECT_CARDS_SCHEMA = {
    "type": "object", "additionalProperties": False,
    "properties": {"all": {"type": "boolean"}, "indices": {"type": "array", "items": INDEX_SCHEMA}},
    "required": ["all", "indices"],
}


def verb_card_schema(language):
    fields = (*CARD_SCHEMA["required"], *VERB_FIELDS[language])
    properties = dict.fromkeys(fields, TEXT_SCHEMA)
    if language == "nl":
        properties["auxiliary"] = {"type": "string", "enum": ["hebben", "zijn"]}
        properties["english_forms"] = {
            "anyOf": [{
                "type": "object",
                "properties": dict.fromkeys(("base", "past", "participle"), TEXT_SCHEMA),
                "required": ["base", "past", "participle"],
                "additionalProperties": False,
            }, {"type": "null"}],
        }
    return {**CARD_SCHEMA, "properties": properties, "required": list(properties)}


def verb_deck_schema(language, edit=False):
    card = verb_card_schema(language)
    items = {"type": "array", "items": card}
    if not edit:
        return {**DECK_SCHEMA, "properties": {**DECK_SCHEMA["properties"], "cards": items}}
    replacement = {
        **card,
        "properties": {"index": INDEX_SCHEMA, **card["properties"]},
        "required": ["index", *card["required"]],
    }
    return {
        **EDIT_SCHEMA,
        "properties": {**EDIT_SCHEMA["properties"], "add": items, "replace": {"type": "array", "items": replacement}},
    }


def photo_deck_schema(language):
    verb = verb_card_schema(language)
    examples = {
        "type": "array",
        "items": {
            "type": "object",
            "properties": {
                "form": {"type": "string", "enum": list(form_labels(language))},
                "sentence": TEXT_SCHEMA,
            },
            "required": ["form", "sentence"],
            "additionalProperties": False,
        },
    }
    verb["properties"]["examples"] = examples
    verb["required"].append("examples")
    properties = {
        **DECK_SCHEMA["properties"],
        "photo_verbs": {"type": "array", "items": verb},
        "uncertain": {"type": "array", "items": INDEX_SCHEMA},
    }
    return {**DECK_SCHEMA, "properties": properties, "required": list(properties)}


class GenerationError(RuntimeError):
    """Safe message to display without exposing the API response or credentials."""

    def __init__(self, template, **values):
        super().__init__(say("nl", template, **values))
        self.template = template
        self.values = values

    def localized(self, language):
        return say(language, self.template, **self.values)


class RetryableGenerationError(GenerationError):
    """The provider can be retried without changing the request."""


def clean(text, maximum):
    if not isinstance(text, str) or any(ord(char) < 32 for char in text):
        raise GenerationError("The generated deck contains invalid text. Try another topic.")
    text = " ".join(text.split())
    if not text or len(text) > maximum:
        raise GenerationError("The generated deck contains text of an unsupported length.")
    return text


def validate_deck(result, verb_language=None):
    if not isinstance(result, dict) or not isinstance(result.get("cards"), list):
        raise GenerationError("The AI did not return a usable deck.")
    name = clean(result.get("name"), 42)
    cards = []
    terms, prompts = set(), set()
    for entry in result["cards"]:
        if not isinstance(entry, dict):
            raise GenerationError("The AI did not return a usable card.")
        prompt, answer = clean(entry.get("prompt"), 85), clean(entry.get("answer"), 64)
        term, cue = normalized(answer), normalized(prompt)
        if term and cue and term not in terms and cue not in prompts:
            card = {"prompt": prompt, "answer": answer}
            if verb_language is not None:
                forms = {field: clean(entry.get(field), 64).lower() for field in VERB_FIELDS[verb_language]}
                if (
                    not VERB_FORM.fullmatch(term) or term.startswith("to ")
                    or not all(VERB_FORM.fullmatch(value) for value in forms.values())
                    or verb_language == "nl" and forms["auxiliary"] not in {"hebben", "zijn"}
                ):
                    raise GenerationError("The AI returned invalid verb forms. Try again.")
                card.update(forms, answer=term)
                if verb_language == "nl":
                    english = english_gloss_forms(prompt, entry.get("english_forms"))
                    if english:
                        card["english_forms"] = dict(zip(("base", "past", "participle"), english, strict=True))
            else:
                example = validate_word_example(entry.get("example"), answer)
                if example:
                    card["example"] = example
            terms.add(term)
            prompts.add(cue)
            cards.append(card)
    if not cards:
        raise GenerationError("The AI returned no usable cards. Try another topic.")
    deck = {"name": name, "cards": cards}
    if verb_language is not None:
        deck["verb_language"] = verb_language
    return deck


def validate_photo_deck(result, language):
    keys = ("cards", "photo_verbs", "uncertain")
    if not isinstance(result, dict) or not all(isinstance(result.get(key), list) for key in keys):
        raise GenerationError("The AI did not return a usable deck.")
    if not result["cards"] and not result["photo_verbs"]:
        raise GenerationError("No readable vocabulary found. Send a clearer photo of the list.")
    name = clean(result.get("name"), 42)
    vocabulary = result["cards"]
    if language == "en":
        cyrillic = re.compile(r"[А-Яа-яЁё]")
        for card in vocabulary:
            if not isinstance(card, dict):
                continue
            prompt, answer = card.get("prompt"), card.get("answer")
            if (
                isinstance(prompt, str) and isinstance(answer, str)
                and cyrillic.search(answer) and not cyrillic.search(prompt)
            ):
                card["prompt"], card["answer"] = answer, prompt
    words = validate_deck({"name": name, "cards": vocabulary})["cards"] if vocabulary else []
    verbs = validate_deck({"name": name, "cards": result["photo_verbs"]}, language)["cards"] if result["photo_verbs"] else []
    entries = {normalized(entry["answer"]): entry for entry in reversed(result["photo_verbs"])}
    for card in verbs:
        verb = verb_from_entry(language, card)
        card["examples"] = []
        examples = entries[card["answer"]].get("examples", [])
        if not isinstance(examples, list):
            continue
        for example in examples[:2]:
            if not isinstance(example, dict) or example.get("form") not in form_labels(language):
                continue
            try:
                sentence = clean(example.get("sentence"), 160)
            except GenerationError:
                continue
            sentence = re.sub(r"_{2,}", "___", sentence)
            if "___" not in sentence:
                _, answer = verb.exercise(example["form"])
                pattern = rf"(?<!\w){re.escape(answer)}(?!\w)"
                sentence = re.sub(pattern, "___", sentence, count=1, flags=re.IGNORECASE)
            if sentence.count("___") == 1:
                card["examples"].append({"form": example["form"], "sentence": sentence})
    uncertain = sorted({row for row in result["uncertain"] if type(row) is int and row > 0})[:20]
    return {"name": name, "cards": words, "photo_verbs": verbs, "uncertain": uncertain}


def apply_draft_edit(draft, changes):
    """Apply the proposed operations only when the whole revised draft is valid."""
    if not isinstance(changes, dict) or set(changes) != set(EDIT_SCHEMA["required"]):
        raise GenerationError("The AI edit could not be applied. Your draft is intact.")
    cards = draft["cards"]
    keep = changes["keep_first"]
    if keep is None:
        keep = len(cards)
    if type(keep) is not int or not min(1, len(cards)) <= keep <= len(cards):
        raise GenerationError("The AI chose an invalid number of cards. Your draft is intact.")

    def index(value):
        if type(value) is not int or not 1 <= value <= len(cards):
            raise GenerationError("The AI referred to a card outside the draft. Try again.")
        return value

    remove, replace, add = (changes[key] for key in ("remove", "replace", "add"))
    if not all(isinstance(part, list) for part in (remove, replace, add)):
        raise GenerationError("The AI edit could not be applied. Your draft is intact.")
    removed = {index(value) for value in remove}
    replacements = {}
    verb_language = draft.get("verb_language")
    required = {"index", *CARD_SCHEMA["required"], *VERB_FIELDS.get(verb_language, ())}
    optional = {"example"} if verb_language is None else {"english_forms"} if verb_language == "nl" else set()
    for card in replace:
        if not isinstance(card, dict) or not required <= card.keys() <= required | optional:
            raise GenerationError("The AI returned an invalid card replacement.")
        position = index(card["index"])
        if position > keep or position in replacements or position in removed:
            raise GenerationError("The AI proposed conflicting edits for one card.")
        replacements[position] = {field: value for field, value in card.items() if field != "index"}
    edited = [
        replacements.get(i, card) for i, card in enumerate(cards[:keep], 1)
        if i not in removed
    ] + add
    name = draft["name"] if changes["name"] is None else changes["name"]
    valid = validate_deck({"name": name, "cards": edited}, verb_language)
    if len(valid["cards"]) != len(edited):
        raise GenerationError("The edit would introduce duplicate cards. Your draft is intact.")
    if draft.get("number_drill") and any(not card["prompt"].isdigit() for card in valid["cards"]):
        raise GenerationError("Prompts in a number drill must be digits. Your draft is intact.")
    revised = {**draft, **valid}
    revised.pop("requested", None)
    return revised
