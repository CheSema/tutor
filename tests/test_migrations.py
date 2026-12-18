import sqlite3
from contextlib import closing
from unittest import TestCase
from unittest.mock import patch

from vocab_tutor.storage.migrations import MIGRATIONS, migrate


class MigrationTests(TestCase):
    def setUp(self):
        self.db = self.enterContext(closing(sqlite3.connect(":memory:")))

    def test_legacy_draft_is_moved_once(self):
        self.db.executescript("""
            CREATE TABLE pilot_ai_drafts(user_id INTEGER PRIMARY KEY, language TEXT, draft TEXT);
            INSERT INTO pilot_ai_drafts VALUES (1,'en','{}');
        """)
        migrate(self.db, "profile")
        changes = self.db.total_changes
        migrate(self.db, "profile")
        self.assertEqual(changes, self.db.total_changes)
        self.assertEqual(self.db.execute("SELECT * FROM pilot_language_drafts").fetchall(), [(1, "en", "{}")])
        self.assertEqual(self.db.execute("SELECT * FROM pilot_ai_drafts").fetchall(), [])

    def test_older_guests_stay_pending(self):
        self.db.executescript("CREATE TABLE guests(id INTEGER PRIMARY KEY); INSERT INTO guests VALUES(1);")
        migrate(self.db, "registry")
        self.assertEqual(self.db.execute("SELECT id, approved FROM guests").fetchall(), [(1, 0)])

    def test_unsupported_version_and_incorrect_role_are_rejected(self):
        migrate(self.db, "usage")
        with self.assertRaisesRegex(ValueError, "Wrong database"):
            migrate(self.db, "profile")
        with self.db:
            self.db.execute("UPDATE tutor_schema SET version=99")
        with self.assertRaisesRegex(ValueError, "Unsupported"):
            migrate(self.db, "usage")
        self.assertEqual(self.db.execute("SELECT version FROM tutor_schema").fetchone()[0], 99)

    def test_failed_upgrade_rolls_back_schema_and_data(self):
        migrate(self.db, "usage")
        with self.db:
            self.db.execute("INSERT INTO generations VALUES ('2026-01-01', 1, 3)")

        def broken(conn):
            conn.execute("DELETE FROM generations")
            conn.execute("CREATE TABLE extra(id INTEGER)")
            raise RuntimeError("interrupted")

        with patch.dict(MIGRATIONS, usage=(*MIGRATIONS["usage"], broken)):
            with self.assertRaisesRegex(RuntimeError, "interrupted"):
                migrate(self.db, "usage")
        self.assertEqual(self.db.execute("SELECT n FROM generations").fetchone()[0], 3)
        self.assertIsNone(self.db.execute("SELECT name FROM sqlite_schema WHERE name='extra'").fetchone())
        self.assertEqual(self.db.execute("SELECT version FROM tutor_schema").fetchone()[0], 1)
