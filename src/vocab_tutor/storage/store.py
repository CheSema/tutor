"""SQLite storage for Tutor's production cards and first-attempt history."""

import json
import sqlite3
from contextlib import nullcontext
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from fsrs import Card, Rating, Scheduler

from vocab_tutor.core.answers import SKILL, normalized

SCHEMA = """
CREATE TABLE IF NOT EXISTS words (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL,
    language TEXT NOT NULL,
    term TEXT NOT NULL,
    translation TEXT NOT NULL,
    example TEXT,
    created_at TEXT NOT NULL,
    due_at TEXT NOT NULL,
    fsrs_card TEXT NOT NULL,
    reps INTEGER NOT NULL DEFAULT 0,
    lapses INTEGER NOT NULL DEFAULT 0,
    interval_days REAL NOT NULL DEFAULT 0,
    stability REAL NOT NULL DEFAULT 0,
    difficulty REAL NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS tutor_terms ON words(user_id, language, term);
CREATE TABLE IF NOT EXISTS fsrs_cards (
    word_id INTEGER REFERENCES words ON DELETE CASCADE,
    direction TEXT NOT NULL,
    opened_at TEXT NOT NULL,
    card TEXT NOT NULL,
    due_at TEXT NOT NULL,
    reps INTEGER NOT NULL DEFAULT 0,
    lapses INTEGER NOT NULL DEFAULT 0,
    interval_days REAL NOT NULL DEFAULT 0,
    stability REAL NOT NULL DEFAULT 0,
    difficulty REAL NOT NULL DEFAULT 0,
    PRIMARY KEY(word_id, direction)
);
CREATE INDEX IF NOT EXISTS tutor_due ON fsrs_cards(direction, due_at);
CREATE TABLE IF NOT EXISTS review_log (
    id INTEGER PRIMARY KEY,
    word_id INTEGER NOT NULL REFERENCES words ON DELETE CASCADE,
    reviewed_at TEXT NOT NULL,
    direction TEXT,
    grade INTEGER NOT NULL,
    exercise_type TEXT,
    response_text TEXT,
    is_practice INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS tutor_history ON review_log(word_id, reviewed_at);
"""


def connect(path):
    conn = sqlite3.connect(path)
    try:
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON")
        conn.execute("PRAGMA journal_mode = WAL")
        conn.executescript(SCHEMA)
        return conn
    except Exception:
        conn.close()
        raise


def _now():
    return datetime.now(UTC)


def _iso(value):
    return value.isoformat()


@dataclass(frozen=True)
class Word:
    id: int
    user_id: int
    language: str
    term: str
    translation: str
    example: str | None
    due_at: datetime
    reps: int
    lapses: int


class Store:
    def __init__(self, conn):
        self.conn = conn
        self.scheduler = Scheduler()

    def get_word(self, word_id):
        row = self.conn.execute("SELECT * FROM words WHERE id=?", (word_id,)).fetchone()
        if row is None:
            return None
        return Word(row["id"], row["user_id"], row["language"], row["term"],
                    row["translation"], row["example"], datetime.fromisoformat(row["due_at"]),
                    row["reps"], row["lapses"])

    def find_word(self, user_id, language, term):
        target = normalized(term)
        for key, candidate in self.conn.execute(
            "SELECT id,term FROM words WHERE user_id=? AND language=?", (user_id, language)
        ):
            if normalized(candidate) == target:
                return self.get_word(key)
        return None

    def add_word(self, user_id, language, term, translation, *, example=None,
                 initial_skill=SKILL, commit=True, check_duplicate=True):
        with self.conn if commit else nullcontext():
            if check_duplicate and self.find_word(user_id, language, term):
                raise ValueError(f"Duplicate term: {term}")
            card = Card()
            due = _iso(card.due)
            data = json.dumps(card.to_dict())
            key = self.conn.execute(
                """INSERT INTO words(user_id,language,term,translation,example,created_at,due_at,fsrs_card)
                   VALUES (?,?,?,?,?,?,?,?)""",
                (user_id, language, term, translation, example, due, due, data),
            ).lastrowid
            self.conn.execute(
                "INSERT INTO fsrs_cards(word_id,direction,opened_at,card,due_at) VALUES (?,?,?,?,?)",
                (key, initial_skill, due, data, due),
            )
            return self.get_word(key)

    def _log(self, key, when, grade, event, response, direction):
        self.conn.execute(
            """INSERT INTO review_log(word_id,reviewed_at,grade,exercise_type,response_text,direction,is_practice)
               VALUES (?,?,?,?,?,?,?)""",
            (key, _iso(when), {"again": 0, "good": 2}[grade], event, response, direction, direction is None),
        )

    def log_practice(self, word_id, grade, event, response, *, commit=True):
        with self.conn if commit else nullcontext():
            self._log(word_id, _now(), grade, event, response, None)

    def record_review(self, word_id, grade, event, response, *, direction=SKILL,
                      commit=True, minimum_interval=None):
        with self.conn if commit else nullcontext():
            row = self.conn.execute(
                "SELECT card FROM fsrs_cards WHERE word_id=? AND direction=?", (word_id, direction)
            ).fetchone()
            if row is None:
                raise KeyError((word_id, direction))
            now = _now()
            rating = {"again": Rating.Again, "good": Rating.Good}[grade]
            card, _ = self.scheduler.review_card(Card.from_dict(json.loads(row[0])), rating, review_datetime=now)
            if minimum_interval:
                card.due = max(card.due, now + minimum_interval)
            values = (json.dumps(card.to_dict()), _iso(card.due), (card.due - now) / timedelta(days=1),
                      card.stability, card.difficulty, grade == "again", word_id)
            # Keep the profile's legacy word summary in sync with its production card.
            fields = "due_at=?, interval_days=?, stability=?, difficulty=?, reps=reps+1, lapses=lapses+?"
            self.conn.execute(f"UPDATE fsrs_cards SET card=?, {fields} WHERE word_id=? AND direction=?",
                              (*values, direction))
            self.conn.execute(f"UPDATE words SET fsrs_card=?, {fields} WHERE id=?", values)
            self._log(word_id, now, grade, event, response, direction)
