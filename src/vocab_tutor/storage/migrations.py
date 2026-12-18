"""Transactional SQLite upgrades. Version zero is an unversioned Tutor database."""

import sqlite3

from vocab_tutor.storage import schema


def _apply(conn, script):
    # executescript may commit an open transaction. Keep trigger bodies intact.
    statement = ""
    for line in script.splitlines(keepends=True):
        statement += line
        if sqlite3.complete_statement(statement):
            conn.execute(statement)
            statement = ""
    if statement.strip():
        raise ValueError("Incomplete migration SQL")


def _profile_v1(conn):
    for sql in (schema.WORD_SCHEMA, schema.SOURCE_SCHEMA, schema.VERB_SCHEMA,
                schema.SET_CARD_SCHEMA, schema.WORD_EXAMPLE_SCHEMA, schema.CATALOG_SCHEMA):
        _apply(conn, sql)
    conn.execute("INSERT OR IGNORE INTO pilot_language_drafts SELECT * FROM pilot_ai_drafts")
    conn.execute("DELETE FROM pilot_ai_drafts")
    _apply(conn, schema.CARD_VIEWS)


def _registry_v1(conn):
    _apply(conn, schema.REGISTRY_SCHEMA)
    if "approved" not in {row[1] for row in conn.execute("PRAGMA table_info(guests)")}:
        conn.execute("ALTER TABLE guests ADD COLUMN approved INTEGER NOT NULL DEFAULT 0")


def _usage_v1(conn):
    _apply(conn, schema.USAGE_SCHEMA)


MIGRATIONS = {"profile": (_profile_v1,), "registry": (_registry_v1,), "usage": (_usage_v1,)}
MARKERS = {"profile": "words", "registry": "guests", "usage": "generations"}


def migrate(conn, role):
    steps = MIGRATIONS[role]
    if conn.in_transaction:
        raise ValueError("Migrate before opening a transaction")
    # Most opens are for an existing guest. Avoid taking a write lock in that case.
    if conn.execute("SELECT 1 FROM sqlite_schema WHERE name='tutor_schema'").fetchone():
        if dict(conn.execute("SELECT role, version FROM tutor_schema")) == {role: len(steps)}:
            if role != "profile" or conn.execute(
                "SELECT COUNT(*) FROM sqlite_schema WHERE type='view' "
                "AND name IN ('pilot_card_defaults', 'pilot_deck_cards')"
            ).fetchone()[0] == 2:
                return
    # Keep a Tutor-specific version so other SQLite tools can retain user_version.
    with conn:
        conn.execute("BEGIN IMMEDIATE")
        tables = {r[0] for r in conn.execute("SELECT name FROM sqlite_schema WHERE type='table'")}
        if any(name in tables and kind != role for kind, name in MARKERS.items()):
            raise ValueError(f"Wrong database for Tutor {role}")
        conn.execute("CREATE TABLE IF NOT EXISTS tutor_schema(role TEXT PRIMARY KEY, version INTEGER NOT NULL)")
        versions = dict(conn.execute("SELECT role, version FROM tutor_schema"))
        if set(versions) - {role}:
            raise ValueError(f"Wrong database for Tutor {role}")
        current = versions.get(role, 0)
        if current < 0 or current > len(steps):
            raise ValueError(f"Unsupported Tutor {role} schema version {current}")
        for version, step in enumerate(steps[current:], current + 1):
            step(conn)
            conn.execute("INSERT OR REPLACE INTO tutor_schema VALUES (?, ?)", (role, version))
        if role == "profile" and current == len(steps):
            # Older maintenance scripts can drop derived views during a restore.
            _apply(conn, schema.CARD_VIEWS)


def connect(path, role="profile", **options):
    conn = sqlite3.connect(path, **options)
    try:
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON")
        migrate(conn, role)
        if role == "profile":
            conn.execute("PRAGMA journal_mode = WAL")
        return conn
    except Exception:
        conn.close()
        raise
