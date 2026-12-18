"""Initial schema for all supported database roles. Append future changes in migrations."""

WORD_SCHEMA = """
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

REGISTRY_SCHEMA = """
CREATE TABLE IF NOT EXISTS guests (
    id INTEGER PRIMARY KEY,
    display_name TEXT NOT NULL DEFAULT '',
    username TEXT NOT NULL DEFAULT '',
    joined_at TEXT,
    last_seen TEXT,
    banned INTEGER NOT NULL DEFAULT 0,
    approved INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS guest_activity (
    user_id INTEGER NOT NULL,
    report_date TEXT NOT NULL,
    PRIMARY KEY (user_id, report_date)
);
CREATE TABLE IF NOT EXISTS notices (
    key TEXT PRIMARY KEY,
    body TEXT NOT NULL,
    ban_user INTEGER,
    sent_at TEXT
);
CREATE TABLE IF NOT EXISTS approval_notices (
    user_id INTEGER PRIMARY KEY,
    queued_at TEXT NOT NULL
);
"""

CATALOG_SCHEMA = """
CREATE TABLE IF NOT EXISTS pilot_starter_catalogs (
    user_id INTEGER NOT NULL, version TEXT NOT NULL, PRIMARY KEY (user_id, version)
);
"""

USAGE_SCHEMA = """
CREATE TABLE IF NOT EXISTS generations (
    day TEXT, user_id INTEGER, n INTEGER, PRIMARY KEY(day, user_id)
);
"""
