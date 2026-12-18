"""Study language, card imports and collection membership for Tutor."""

import csv
import json
from collections import Counter
from pathlib import Path

from vocab_tutor.core.answers import SKILL
from vocab_tutor.core.recall import confirmed_word_ids
from vocab_tutor.core.text import normalized
from vocab_tutor.languages.english.starter import ENGLISH_STARTER
from vocab_tutor.languages.verbs import (
    VERB_DECK_SOURCE,
    exercise_cards,
    find_verb,
    starter_verbs,
    verb_language,
)
from vocab_tutor.storage.store import Store


class DeckCatalog:
    def __init__(self, store: Store, user_id: int):
        self.store = store
        self.conn = store.conn
        self.user_id = user_id

    @property
    def study_language(self) -> str:
        row = self.conn.execute(
            "SELECT language FROM pilot_study_language WHERE user_id = ?", (self.user_id,),
        ).fetchone()
        return row["language"] if row else "nl"

    def choose_language(self, language: str) -> None:
        with self.conn:
            self.conn.execute("BEGIN IMMEDIATE")
            if language == "en" and not self.conn.execute(
                "SELECT 1 FROM words WHERE user_id = ? AND language = 'en' LIMIT 1", (self.user_id,),
            ).fetchone():
                for unit, cards in ENGLISH_STARTER.items():
                    for answer, prompt in cards:
                        word = self.store.add_word(
                            self.user_id, "en", answer, prompt, initial_skill=SKILL, commit=False,
                        )
                        self.conn.execute(
                            "INSERT INTO pilot_sources VALUES (?, ?, ?, ?)",
                            (word.id, "English A1", unit, ""),
                        )
            self.conn.execute(
                """INSERT INTO pilot_study_language VALUES (?, ?)
                   ON CONFLICT (user_id) DO UPDATE SET language = excluded.language""",
                (self.user_id, language),
            )

    def import_deck(self, path: Path) -> None:
        with path.open(encoding="utf-8-sig", newline="") as stream:
            rows = list(csv.DictReader(stream, delimiter="\t"))
        for row in rows:
            term, prompt = row["term"].strip(), row["prompt"].strip()
            if not term or not prompt:
                raise ValueError(f"Empty term or prompt in {path}")
            word = self.store.find_word(self.user_id, "nl", term)
            if word is None:
                word = self.store.add_word(
                    self.user_id, "nl", term, prompt, initial_skill=SKILL,
                )
            elif normalized(word.translation) != normalized(prompt):
                raise ValueError(f"Conflicting English prompt for {term!r}")
            with self.conn:
                self.conn.execute(
                    "INSERT OR IGNORE INTO pilot_sources VALUES (?, ?, ?, ?)",
                    (word.id, row["source"], row["unit"], row["locator"]),
                )

    def seed_verbs(self, language: str = "nl") -> None:
        with self.conn:
            self.conn.execute("BEGIN IMMEDIATE")
            self.add_starter_verbs(language)

    def add_starter_verbs(self, language: str, collection: tuple[str, str] | None = None):
        return self._install_verbs(language, tuple(starter_verbs(language).values()), collection)

    def _install_verbs(self, language, verbs, collection: tuple[str, str] | None = None):
        stored_language = verb_language(language)
        existing = {
            row["term"]: row["id"] for row in self.conn.execute(
                "SELECT term, id FROM words WHERE user_id = ? AND language = ?",
                (self.user_id, stored_language),
            )
        }
        added = attached = 0
        for key, form, question, answer in exercise_cards(language, verbs):
            word_id = existing.get(key)
            if word_id is None:
                word_id = self.store.add_word(
                    self.user_id, stored_language, key, question,
                    initial_skill=SKILL, commit=False, check_duplicate=False,
                ).id
                added += 1
            self.conn.execute(
                "INSERT OR IGNORE INTO pilot_verb_forms VALUES (?, ?, ?)", (word_id, form, answer),
            )
            if collection is not None:
                attached += self.conn.execute(
                    "INSERT OR IGNORE INTO pilot_sources VALUES (?, ?, ?, '')",
                    (word_id, *collection),
                ).rowcount
        return added, attached

    def save_verb_set(self, language, name, entries, *, source: str = VERB_DECK_SOURCE):
        verbs = self.register_verbs(language, entries)
        return self._install_verbs(language, verbs, (source, name))

    def register_verbs(self, language, entries):
        starters = starter_verbs(language)
        self._install_verbs(language, tuple(starters.values()))
        verbs = []
        for entry in entries:
            lemma = entry["answer"]
            if lemma in starters:
                verbs.append(starters[lemma])
                continue
            self.conn.execute(
                "INSERT OR IGNORE INTO pilot_verb_entries VALUES (?, ?, ?, ?)",
                (self.user_id, language, lemma, json.dumps(entry, ensure_ascii=False)),
            )
            verbs.append(find_verb(self.conn, self.user_id, language, lemma))
        return verbs

    def collections(self, language: str | None = None) -> list[tuple[str, str]]:
        language = language or self.study_language
        rows = self.conn.execute(
            """SELECT DISTINCT p.source, p.unit FROM pilot_sources p
               JOIN words w ON w.id = p.word_id WHERE w.user_id = ? AND w.language IN (?, ?)
               ORDER BY p.source, p.unit""",
            (self.user_id, language, verb_language(language)),
        )
        return [(r["source"], r["unit"]) for r in rows]

    def rename_collection(self, collection: tuple[str, str], name: str) -> None:
        source, old = collection
        language = self.study_language
        if name == old:
            return
        with self.conn:
            self.conn.execute("BEGIN IMMEDIATE")
            if (source, name) in self.collections(language):
                raise ValueError("A set with that name already exists.")
            changed = self.conn.execute(
                """UPDATE pilot_sources SET unit = ?
                   WHERE source = ? AND unit = ? AND word_id IN (
                       SELECT id FROM words WHERE user_id = ? AND language IN (?, ?)
                   )""",
                (name, source, old, self.user_id, language, verb_language(language)),
            ).rowcount
            if not changed:
                raise ValueError("That set no longer exists.")

    def collection_progress(self) -> list[tuple[str, str, int, int]]:
        language = self.study_language
        confirmed = (
            confirmed_word_ids(self.conn, self.user_id, language)
            | confirmed_word_ids(self.conn, self.user_id, verb_language(language))
        )
        rows = self.conn.execute(
            """SELECT DISTINCT p.source, p.unit, w.id FROM pilot_sources p
               JOIN words w ON w.id = p.word_id WHERE w.user_id = ? AND w.language IN (?, ?)
               ORDER BY p.source, p.unit""",
            (self.user_id, language, verb_language(language)),
        )
        totals, learned = Counter(), Counter()
        for row in rows:
            key = row["source"], row["unit"]
            totals[key] += 1
            if row["id"] in confirmed:
                learned[key] += 1
        return [(source, unit, learned[source, unit], total) for (source, unit), total in totals.items()]
