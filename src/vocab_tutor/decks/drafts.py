"""Per-user draft storage and atomic saves to the deck catalog."""

from __future__ import annotations

import json
from collections import defaultdict
from typing import TYPE_CHECKING

from vocab_tutor.core.answers import SKILL
from vocab_tutor.core.text import normalized
from vocab_tutor.decks.examples import fill_word_example, validate_word_example
from vocab_tutor.languages.verbs import form_labels, verb_from_entry, verb_language
from vocab_tutor.locales.messages import say
from vocab_tutor.storage.cards import save_card_override

if TYPE_CHECKING:
    from vocab_tutor.profile import Profile


class DeckDraft:
    def __init__(self, profile: Profile):
        self.profile = profile
        self.conn = profile.conn

    def load(self, language: str | None = None):
        return self.conn.execute(
            "SELECT language, draft FROM pilot_language_drafts WHERE user_id = ? AND language = ?",
            (self.profile.user_id, language or self.profile.study_language),
        ).fetchone()

    def set(self, language: str, draft=None):
        with self.conn:
            self.conn.execute(
                """INSERT INTO pilot_language_drafts VALUES (?, ?, ?)
                   ON CONFLICT(user_id, language) DO UPDATE SET draft = excluded.draft""",
                (self.profile.user_id, language, json.dumps(draft) if draft is not None else None),
            )

    def clear(self):
        with self.conn:
            self.delete_in_transaction(self.profile.study_language)

    def delete_in_transaction(self, language: str):
        """Delete a draft as part of the caller’s transaction."""
        self.conn.execute(
            "DELETE FROM pilot_language_drafts WHERE user_id = ? AND language = ?",
            (self.profile.user_id, language),
        )

    def saved_entry_indices(self, language, draft):
        rows = self.conn.execute(
            """SELECT DISTINCT key, answer, form FROM pilot_deck_cards
               WHERE user_id = ? AND language IN (?, ?)""",
            (self.profile.user_id, language, verb_language(language)),
        )
        saved_answers = set()
        saved_forms = defaultdict(set)
        for row in rows:
            if row["form"] in (None, "infinitive"):
                saved_answers.add(normalized(row["answer"]))
            if row["form"] is not None:
                lemma = normalized(row["key"].partition(":")[0])
                saved_forms[lemma].add(row["form"])

        required_forms = set(form_labels(language))
        saved_verbs = {lemma for lemma, forms in saved_forms.items() if required_forms <= forms}
        existing = saved_verbs if draft.get("verb_language") == language else saved_answers
        matches = {"cards": [
            i for i, card in enumerate(draft["cards"], 1) if normalized(card["answer"]) in existing
        ]}
        if "photo_verbs" in draft:
            matches["photo_verbs"] = [
                i for i, verb in enumerate(draft["photo_verbs"], 1) if normalized(verb["answer"]) in saved_verbs
            ]
        return matches

    def without_saved_entries(self, language, draft):
        revised = dict(draft)
        removed = 0
        for field, matches in self.saved_entry_indices(language, draft).items():
            if matches:
                indices = set(matches)
                revised[field] = [entry for i, entry in enumerate(draft[field], 1) if i not in indices]
                removed += len(matches)
        if removed:
            revised.pop("requested", None)
        return revised, removed

    def _save_photo_examples(self, language, collection, entries):
        labels = form_labels(language)
        for entry in entries:
            verb = verb_from_entry(language, entry)
            for example in entry["examples"]:
                form = example["form"]
                _, expected = verb.exercise(form)
                row = self.conn.execute(
                    """SELECT w.id, v.answer FROM words w JOIN pilot_verb_forms v ON v.word_id = w.id
                       WHERE w.user_id = ? AND w.language = ? AND w.term = ?""",
                    (self.profile.user_id, verb_language(language), f"{verb.lemma}:{form}"),
                ).fetchone()
                if row is None or normalized(row["answer"]) != normalized(expected):
                    continue
                prompt = f"{entry['prompt']} · {say(language, labels[form])}\n{example['sentence']}"
                save_card_override(self.conn, row["id"], collection, prompt, row["answer"], replace=False)

    def save(self, language: str, draft) -> tuple[int, int]:
        added = attached = 0
        source = "Numbers" if draft.get("number_drill") else "AI decks"
        with self.conn:
            self.conn.execute("BEGIN IMMEDIATE")
            if draft.get("verb_language") == language:
                result = self.profile.decks.save_verb_set(language, draft["name"], draft["cards"], source=source)
                self.delete_in_transaction(language)
                return result
            rows = self.conn.execute(
                "SELECT id, term, translation FROM words WHERE user_id = ? AND language = ?",
                (self.profile.user_id, language),
            )
            terms, prompts = {}, set()
            for row in rows:
                terms[normalized(row["term"])] = row["id"]
                prompts.add(normalized(row["translation"]))
            for entry in draft["cards"]:
                answer, prompt = entry["answer"], entry["prompt"]
                key = normalized(answer)
                example = validate_word_example(entry.get("example"), answer)
                word_id = terms.get(key)
                if word_id is None:
                    if normalized(prompt) in prompts:
                        continue
                    word = self.profile.store.add_word(
                        self.profile.user_id, language, answer, prompt, example=example, initial_skill=SKILL,
                        commit=False, check_duplicate=False,
                    )
                    word_id = word.id
                    terms[key] = word_id
                    prompts.add(normalized(prompt))
                    added += 1
                elif example:
                    fill_word_example(self.conn, word_id, prompt, answer, example)
                attached += self.conn.execute(
                    "INSERT OR IGNORE INTO pilot_sources VALUES (?, ?, ?, ?)",
                    (word_id, source, draft["name"], ""),
                ).rowcount
                if draft.get("number_drill"):
                    self.conn.execute(
                        "INSERT OR IGNORE INTO pilot_numeric_prompts VALUES (?, ?)",
                        (word_id, prompt),
                    )
            photo_verbs = draft.get("photo_verbs")
            if photo_verbs:
                verb_added, verb_attached = self.profile.decks.save_verb_set(
                    language, draft["name"], photo_verbs, source=source,
                )
                self._save_photo_examples(language, (source, draft["name"]), photo_verbs)
                added += verb_added
                attached += verb_attached
            self.delete_in_transaction(language)
        return added, attached
