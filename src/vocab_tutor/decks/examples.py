"""Validate and store the example for the wording a learner sees."""

import re

from vocab_tutor.core.answers import normalized

WORD_EXAMPLE_SCHEMA = """
CREATE TABLE IF NOT EXISTS pilot_word_examples (
    word_id INTEGER NOT NULL REFERENCES words(id) ON DELETE CASCADE,
    prompt TEXT NOT NULL,
    answer TEXT NOT NULL,
    example TEXT NOT NULL,
    PRIMARY KEY (word_id, prompt, answer)
);
CREATE TRIGGER IF NOT EXISTS pilot_reset_word_example
AFTER UPDATE OF term, translation ON words
WHEN (OLD.term != NEW.term OR OLD.translation != NEW.translation)
     AND OLD.example IS NEW.example AND NEW.example IS NOT NULL
BEGIN
    UPDATE words SET example = NULL WHERE id = NEW.id;
END;
"""


def _fold(text):
    return normalized(text.replace("’", "'"))


def validate_word_example(value, answer):
    if not isinstance(value, str) or any(ord(char) < 32 for char in value):
        return None
    sentence = " ".join(value.split())
    if not sentence or len(sentence) > 140 or len(sentence.split()) > 14 or sentence[-1] not in ".?!":
        return None
    unannotated = re.sub(r"\([^)]*\)|\[[^]]*\]|[*]+$", "", answer)
    targets = [answer, *re.split(r"\s*[/;]\s*", unannotated)]
    for target in targets:
        target = _fold(target)
        if target and re.search(rf"(?<!\w){re.escape(target)}(?!\w)", _fold(sentence)):
            return sentence
    return None


def fill_word_example(conn, word_id, prompt, answer, example):
    """Fill a missing example only while the intended wording still exists."""
    updated = conn.execute(
        """UPDATE words SET example = ?
           WHERE id = ? AND term = ? AND translation = ? AND TRIM(COALESCE(example, '')) = ''""",
        (example, word_id, answer, prompt),
    ).rowcount
    if updated:
        return updated
    if not conn.execute("SELECT 1 FROM sqlite_schema WHERE name = 'pilot_set_card_text'").fetchone():
        return 0
    return conn.execute(
        """INSERT OR IGNORE INTO pilot_word_examples (word_id, prompt, answer, example)
           SELECT t.word_id, t.prompt, t.answer, ?
           FROM pilot_set_card_text t JOIN words w ON w.id = t.word_id
           WHERE t.word_id = ? AND t.prompt = ? AND t.answer = ?
             AND (t.prompt != w.translation OR t.answer != w.term) LIMIT 1""",
        (example, word_id, prompt, answer),
    ).rowcount
