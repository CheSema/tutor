"""Resolve and write a card's wording in a collection."""

import json

SET_CARD_SCHEMA = """
CREATE TABLE IF NOT EXISTS pilot_set_card_text (
    word_id INTEGER NOT NULL REFERENCES words(id) ON DELETE CASCADE,
    source TEXT NOT NULL,
    unit TEXT NOT NULL,
    prompt TEXT NOT NULL,
    answer TEXT NOT NULL,
    PRIMARY KEY (word_id, source, unit)
);
CREATE TABLE IF NOT EXISTS pilot_set_card_variants (
    word_id INTEGER NOT NULL,
    source TEXT NOT NULL,
    unit TEXT NOT NULL,
    variants TEXT NOT NULL,
    PRIMARY KEY (word_id, source, unit),
    FOREIGN KEY (word_id, source, unit) REFERENCES pilot_set_card_text(word_id, source, unit)
        ON UPDATE CASCADE ON DELETE CASCADE
);
CREATE INDEX IF NOT EXISTS pilot_sources_by_set ON pilot_sources (source, unit, word_id);
CREATE TRIGGER IF NOT EXISTS pilot_remove_set_card_text
AFTER DELETE ON pilot_sources
WHEN NOT EXISTS (
    SELECT 1 FROM pilot_sources WHERE word_id = OLD.word_id AND source = OLD.source AND unit = OLD.unit
)
BEGIN
    DELETE FROM pilot_set_card_text WHERE word_id = OLD.word_id AND source = OLD.source AND unit = OLD.unit;
END;
CREATE TRIGGER IF NOT EXISTS pilot_rename_set_card_text
AFTER UPDATE OF source, unit ON pilot_sources
WHEN (OLD.source != NEW.source OR OLD.unit != NEW.unit) AND NOT EXISTS (
    SELECT 1 FROM pilot_sources WHERE word_id = OLD.word_id AND source = OLD.source AND unit = OLD.unit
)
BEGIN
    UPDATE pilot_set_card_text SET source = NEW.source, unit = NEW.unit
    WHERE word_id = OLD.word_id AND source = OLD.source AND unit = OLD.unit;
END;
"""

CARD_VIEWS = """
CREATE VIEW IF NOT EXISTS pilot_card_defaults AS
SELECT w.id, w.user_id, w.language, w.term AS key, w.translation AS prompt,
       COALESCE(v.answer, w.term) AS answer, v.form, n.numeral, w.example
FROM words w
LEFT JOIN pilot_verb_forms v ON v.word_id = w.id
LEFT JOIN pilot_numeric_prompts n ON n.word_id = w.id;

CREATE VIEW IF NOT EXISTS pilot_deck_cards AS
WITH wording AS (
    SELECT b.id, b.user_id, b.language, b.key, b.form, p.source, p.unit, p.locator,
           COALESCE(t.prompt, CASE WHEN p.source = 'Numbers' THEN b.numeral END, b.prompt) AS prompt,
           COALESCE(t.answer, b.answer) AS answer,
           a.variants, t.word_id IS NOT NULL AS has_override,
           b.prompt AS base_prompt, b.answer AS base_answer, b.example AS base_example
    FROM pilot_sources p
    JOIN pilot_card_defaults b ON b.id = p.word_id
    LEFT JOIN pilot_set_card_text t ON (t.word_id, t.source, t.unit) = (p.word_id, p.source, p.unit)
    LEFT JOIN pilot_set_card_variants a ON (a.word_id, a.source, a.unit) = (p.word_id, p.source, p.unit)
)
SELECT c.id, c.user_id, c.language, c.key, c.form, c.source, c.unit, c.locator,
       c.prompt, c.answer, c.variants, c.has_override,
       CASE WHEN NOT c.has_override OR (c.prompt, c.answer) = (c.base_prompt, c.base_answer)
            THEN c.base_example ELSE e.example END AS example
FROM wording c
LEFT JOIN pilot_word_examples e ON (e.word_id, e.prompt, e.answer) = (c.id, c.prompt, c.answer);
"""


ACTIVE_VERB = """
    (EXISTS (SELECT 1 FROM pilot_sources p WHERE p.word_id = w.id)
     OR NOT EXISTS (
         SELECT 1 FROM pilot_verb_entries v
         WHERE v.user_id = w.user_id AND v.language || '-verbs' = w.language
           AND v.lemma = substr(w.term, 1, instr(w.term, ':') - 1)
     ))
"""


def review_card(conn, word_id, collection, *, numeric=False):
    if collection is not None:
        card = conn.execute(
            """SELECT language, key, form, prompt, answer, variants, example FROM pilot_deck_cards
               WHERE id = ? AND source = ? AND unit = ? LIMIT 1""",
            (word_id, *collection),
        ).fetchone()
    else:
        card = conn.execute(
            """SELECT c.language, c.key, c.form, c.prompt, c.answer, c.variants, c.example
               FROM pilot_deck_cards c WHERE c.id = ? AND c.has_override
                 AND NOT EXISTS (
                     SELECT 1 FROM pilot_sources p WHERE p.word_id = c.id
                       AND (p.source, p.unit) != (c.source, c.unit)
                 )
               LIMIT 1""",
            (word_id,),
        ).fetchone()
    if card is not None:
        return card
    return conn.execute(
        """SELECT language, key, form, CASE WHEN ? THEN COALESCE(numeral, prompt) ELSE prompt END AS prompt,
                  answer, NULL AS variants, example
           FROM pilot_card_defaults WHERE id = ?""",
        (numeric, word_id),
    ).fetchone()


def save_card_override(conn, word_id, collection, prompt, answer, variants=(), *, replace=True):
    """Write collection wording, preserving existing edits when importing."""
    membership = (word_id, *collection)
    conn.execute(
        """INSERT INTO pilot_set_card_text (word_id, source, unit, prompt, answer) VALUES (?, ?, ?, ?, ?)
           ON CONFLICT(word_id, source, unit) DO UPDATE SET prompt=excluded.prompt, answer=excluded.answer
           WHERE ?""",
        (*membership, prompt, answer, replace),
    )
    if variants:
        conn.execute(
            """INSERT INTO pilot_set_card_variants (word_id, source, unit, variants)
               SELECT word_id, source, unit, ? FROM pilot_set_card_text
               WHERE (word_id, source, unit, prompt, answer) = (?, ?, ?, ?, ?)
               ON CONFLICT(word_id, source, unit) DO UPDATE SET variants=excluded.variants
               WHERE ?""",
            (json.dumps(variants, ensure_ascii=False), *membership, prompt, answer, replace),
        )
    elif replace:
        conn.execute(
            "DELETE FROM pilot_set_card_variants WHERE word_id = ? AND source = ? AND unit = ?",
            membership,
        )
