"""Open a learner profile and connect its deck and review services."""

from __future__ import annotations

from pathlib import Path

from vocab_tutor.core.answers import ARTICLES as ARTICLES
from vocab_tutor.core.answers import LIMIT
from vocab_tutor.core.answers import grade_answer as grade_answer
from vocab_tutor.core.answers import normalized as normalized
from vocab_tutor.core.recall import confirmed_word_ids
from vocab_tutor.core.review import Review, Session
from vocab_tutor.decks.catalog import DeckCatalog
from vocab_tutor.decks.examples import WORD_EXAMPLE_SCHEMA
from vocab_tutor.languages.verbs import VERB_SCHEMA, VerbFeedback
from vocab_tutor.storage.cards import CARD_VIEWS, SET_CARD_SCHEMA
from vocab_tutor.storage.store import Store, connect

SOURCE_SCHEMA = """
CREATE TABLE IF NOT EXISTS pilot_sources (
    word_id INTEGER NOT NULL REFERENCES words(id) ON DELETE CASCADE,
    source TEXT NOT NULL,
    unit TEXT NOT NULL,
    locator TEXT NOT NULL,
    PRIMARY KEY (word_id, source, unit, locator)
);
CREATE TABLE IF NOT EXISTS pilot_sessions (
    user_id INTEGER PRIMARY KEY,
    state TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS pilot_numeric_prompts (
    word_id INTEGER PRIMARY KEY REFERENCES words(id) ON DELETE CASCADE,
    numeral TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS pilot_ai_drafts (
    user_id INTEGER PRIMARY KEY,
    language TEXT NOT NULL,
    draft TEXT
);
CREATE TABLE IF NOT EXISTS pilot_language_drafts (
    user_id INTEGER NOT NULL,
    language TEXT NOT NULL,
    draft TEXT,
    PRIMARY KEY (user_id, language)
);
CREATE TABLE IF NOT EXISTS pilot_study_language (
    user_id INTEGER PRIMARY KEY,
    language TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS pilot_menu_selection (
    user_id INTEGER PRIMARY KEY,
    choices TEXT NOT NULL
);
"""


class Profile:
    def __init__(self, path: str | Path, user_id: int = 1):
        self.conn = connect(path)
        self.conn.executescript(SOURCE_SCHEMA + VERB_SCHEMA + SET_CARD_SCHEMA + WORD_EXAMPLE_SCHEMA + CARD_VIEWS)
        with self.conn:
            self.conn.execute(
                "INSERT OR IGNORE INTO pilot_language_drafts SELECT * FROM pilot_ai_drafts"
            )
            self.conn.execute("DELETE FROM pilot_ai_drafts")
        self.store = Store(self.conn)
        self.user_id = user_id

        self.decks = DeckCatalog(self.store, user_id)
        self.review = Review(self.decks)

    def close(self) -> None:
        self.conn.close()

    @property
    def study_language(self) -> str:
        return self.decks.study_language

    @property
    def session(self) -> Session | None:
        return self.review.session

    @session.setter
    def session(self, value: Session | None) -> None:
        self.review.session = value

    def choose_language(self, language: str) -> None:
        self.decks.choose_language(language)

    def import_deck(self, path: Path) -> None:
        self.decks.import_deck(path)

    def seed_verbs(self, language: str = "nl") -> None:
        self.decks.seed_verbs(language)

    def save_verb_set(self, language, name, entries):
        return self.decks.save_verb_set(language, name, entries)

    def collections(self, language: str | None = None) -> list[tuple[str, str]]:
        return self.decks.collections(language)

    def rename_collection(self, collection: tuple[str, str], name: str) -> None:
        self.decks.rename_collection(collection, name)

    def collection_progress(self) -> list[tuple[str, str, int, int]]:
        return self.decks.collection_progress()

    def start(self, collection: tuple[str, str] | None = None, *, verbs: bool = False) -> str:
        return self.review.start(collection, verbs=verbs)

    def question(self) -> str:
        return self.review.question()

    def pause(self) -> str:
        return self.review.pause()

    def stop(self) -> str:
        return self.review.stop()

    def answer(self, text: str | None) -> str:
        return self.review.answer(text)

    def review_answer(self, text: str | None) -> str | VerbFeedback:
        return self.review.review_answer(text)

    def verb_progress(self) -> str:
        return self.review.verb_progress()

    def progress(self) -> str:
        return self.review.progress()

    def _set_session(self, session: Session | None) -> None:
        self.review._set_session(session)

    def _save_session(self, session: Session | None) -> None:
        self.review._save_session(session)

    def _available(self, collection: tuple[str, str] | None = None):
        return self.review._available(collection)

    def _available_verbs(self, limit=LIMIT):
        return self.review._available_verbs(limit)

    def _confirmed(self, language: str) -> set[int]:
        return confirmed_word_ids(self.conn, self.user_id, language)
