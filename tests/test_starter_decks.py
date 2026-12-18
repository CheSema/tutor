from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

from support import open_profile, save_words

from vocab_tutor.decks.drafts import DeckDraft
from vocab_tutor.decks.editor import SavedDeckEditor
from vocab_tutor.decks.publish import (
    CATALOG_NAME,
    NUMBERS,
    SHARED_SOURCE,
    VERBS,
    collect_catalog,
    install_starter_decks,
    write_catalog,
)
from vocab_tutor.decks.starter import register_guest
from vocab_tutor.profile import Profile


class StarterDeckTests(TestCase):
    def make_catalog(self):
        owner = open_profile(self, "nl")
        save_words(owner, "Private list", {"answer": "de knoop", "prompt": "the knot"})
        save_words(owner, "Book entries", {
            "answer": "de fiets", "prompt": "the bike", "example": "Ik pak de fiets.",
        })
        bike = owner.store.find_word(1, "nl", "de fiets")
        with owner.conn:
            owner.conn.executemany("INSERT INTO pilot_sources VALUES (?, ?, ?, ?)", [
                (bike.id, SHARED_SOURCE, "Chapter 1", "12"),
                (bike.id, SHARED_SOURCE, "Chapter 2", "38"),
                (bike.id, "Learn Dutch", "Lesson 1", "7"),
            ])
        DeckDraft(owner).save("nl", {
            "name": NUMBERS[1], "number_drill": True,
            "cards": [{"answer": "twee", "prompt": "2", "example": "Ik heb twee boeken."}],
        })
        return collect_catalog(owner.conn, owner.user_id)

    def test_catalog_exports_only_selected_word_and_number_sets(self):
        catalog = self.make_catalog()
        self.assertEqual({(card["source"], card["unit"]) for card in catalog["cards"]}, {
            (SHARED_SOURCE, "Chapter 1"), (SHARED_SOURCE, "Chapter 2"), NUMBERS,
        })
        self.assertEqual({card["answer"] for card in catalog["cards"]}, {"de fiets", "twee"})
        self.assertEqual({card["locator"] for card in catalog["cards"] if card["source"] == SHARED_SOURCE}, {"12", "38"})

    def test_current_guest_keeps_card_ids_progress_and_current_round(self):
        catalog = self.make_catalog()
        guest = open_profile(self, "nl", user_id=202)
        old_set = save_words(guest, "Guest list", {"answer": "de fiets", "prompt": "the bicycle"})
        save_words(guest, "Existing numbers", {"answer": "twee", "prompt": "two"})
        guest.seed_verbs()
        word = guest.store.find_word(guest.user_id, "nl", "de fiets")
        verb = guest.store.find_word(guest.user_id, "nl-verbs", "gaan:past")
        guest.start(old_set)
        guest.answer("dnk")
        previous_session = guest.conn.execute("SELECT state FROM pilot_sessions WHERE user_id = ?", (guest.user_id,)).fetchone()[0]
        previous_due = guest.store.get_word(word.id).due_at

        self.assertTrue(install_starter_decks(guest, catalog))
        self.assertFalse(install_starter_decks(guest, catalog))
        self.assertEqual(guest.store.get_word(word.id).due_at, previous_due)
        self.assertEqual(guest.conn.execute("SELECT COUNT(*) FROM review_log WHERE word_id = ?", (word.id,)).fetchone()[0], 1)
        self.assertEqual(guest.conn.execute("SELECT state FROM pilot_sessions WHERE user_id = ?", (guest.user_id,)).fetchone()[0], previous_session)
        editor = SavedDeckEditor(guest)
        self.assertEqual(editor.cards(old_set)[0]["prompt"], "the bicycle")
        for chapter in ("Chapter 1", "Chapter 2"):
            card, = editor.cards((SHARED_SOURCE, chapter))
            self.assertEqual((card["id"], card["prompt"]), (word.id, "the bike"))
        self.assertIn(verb.id, {card["id"] for card in editor.cards(VERBS)})
        self.assertEqual(len(editor.cards(VERBS)), 48)
        guest.stop()
        self.assertIn(" · 2", guest.start(NUMBERS))
        self.assertIn("Ik heb twee boeken.", guest.answer("dnk"))

    def test_new_guest_gets_catalog_and_keeps_small_starter_sets(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            write_catalog(root / CATALOG_NAME, self.make_catalog())
            profile = root / "users" / "222.sqlite3"
            register_guest(profile, 222)
            with closing(Profile(profile, 222)) as guest:
                self.assertIn((SHARED_SOURCE, "Chapter 1"), guest.collections())
                self.assertIn(NUMBERS, guest.collections())
                self.assertIn(("Starter", "Everyday words"), guest.collections())
                self.assertEqual(len(SavedDeckEditor(guest).cards(VERBS)), 48)
                self.assertIsNone(guest.store.find_word(222, "nl", "de knoop"))
                self.assertEqual(guest.conn.execute("SELECT COUNT(*) FROM review_log").fetchone()[0], 0)
                self.assertEqual(guest.conn.execute("PRAGMA foreign_key_check").fetchall(), [])
                self.assertIn("the bike", guest.start((SHARED_SOURCE, "Chapter 1")))
                self.assertIn("Ik pak de fiets.", guest.answer("dnk"))
