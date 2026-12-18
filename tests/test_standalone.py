import json
from contextlib import closing, redirect_stdout
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from vocab_tutor.interfaces.cli import main
from vocab_tutor.profile import Profile


class StandaloneTests(TestCase):
    def test_new_profile_and_restart_without_external_files(self):
        with TemporaryDirectory() as root:
            path = Path(root) / "data" / "test.sqlite3"
            for _ in range(2):
                with patch("sys.argv", ["tutor", "--db", str(path)]), patch("builtins.input", return_value="/quit"):
                    with redirect_stdout(StringIO()):
                        main()
                with closing(Profile(path)) as profile:
                    counts = dict(profile.conn.execute("SELECT language,count(*) FROM words GROUP BY language"))
                    self.assertEqual(counts, {"nl": 30, "nl-verbs": 48})

    def test_review_and_session_can_roll_back_together(self):
        with closing(Profile(":memory:")) as profile:
            store = profile.store
            key = store.add_word(1, "nl", "de roos", "the rose").id
            with self.assertRaises(RuntimeError), profile.conn:
                store.record_review(key, "good", "pilot:correct", "de roos", commit=False)
                raise RuntimeError("session save failed")
            self.assertEqual(store.get_word(key).reps, 0)
            self.assertEqual(profile.conn.execute("SELECT count(*) FROM review_log").fetchone()[0], 0)
            store.record_review(key, "again", "pilot:incorrect", "roos")
            store.log_practice(key, "good", "pilot:correct", "de roos")
            row = profile.conn.execute("SELECT * FROM fsrs_cards").fetchone()
            self.assertEqual((row["reps"], row["lapses"]), (1, 1))
            self.assertEqual(row["due_at"], json.loads(row["card"])["due"])
