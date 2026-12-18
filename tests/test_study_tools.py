import json
from unittest import TestCase

from support import open_profile, save_photo, save_words

from vocab_tutor.decks.editor import SavedDeckEditor
from vocab_tutor.decks.formats import GenerationError
from vocab_tutor.decks.transfer import export, parse
from vocab_tutor.interfaces.menu import Menu
from vocab_tutor.storage.reviews import ReviewStore


class StudyTests(TestCase):
    def setUp(self):
        self.p = open_profile(self, "nl")
        self.menu = Menu(self.p)
        self.deck = save_words(self.p, "Home", {"prompt": "the house", "answer": "het huis"})

    def schedule(self):
        return list(self.p.conn.execute("SELECT * FROM fsrs_cards ORDER BY word_id"))

    def test_article_focus_and_persistence(self):
        self.p.start(self.deck)
        self.p.answer("de huis")
        self.p.answer("het huis")
        before = self.schedule()
        self.assertIn("___ huis", self.menu.handle("/focus"))
        self.p.pause()
        self.p.session = ReviewStore(self.p.conn, self.p.user_id).load_session()
        self.assertIn("___ huis", self.p.start())
        self.assertIn("1/1", self.menu.handle("het"))
        self.assertEqual(self.schedule(), before)
        self.assertIn("Last 7 days · 0/1", self.p.progress())
        self.assertIn("No recent", self.menu.handle("/mistakes"))

    def test_mistakes_course_and_retry(self):
        self.p.start(self.deck)
        self.p.answer(None)
        self.p.stop()
        self.p.choose_language("en")
        self.menu.handle("/mistakes")
        self.assertIsNone(self.p.session)
        self.p.choose_language("nl")
        before = self.schedule()
        self.assertIn("the house", self.menu.handle("/mistakes"))
        self.p.answer("wrong")
        self.p.answer("het huis")
        self.assertIn("the house", self.menu.handle("/mistakes"))
        self.p.answer("het huis")
        self.assertEqual(self.schedule(), before)
        self.assertIsNone(self.p.session)

    def test_irregular_form(self):
        self.p.choose_language("en")
        collection = save_photo(self.p)
        card = next(c for c in SavedDeckEditor(self.p).cards(collection) if c["key"] == "write:past")
        self.p.store.record_review(card["id"], "again", "pilot:incorrect", "writed")
        self.assertIn("write → ___ → written", self.menu.handle("/focus"))
        self.assertIn("1 из 1", self.p.answer("wrote"))

    def test_hints_and_forecast(self):
        save_words(self.p, "Other", *[dict(prompt=f"prompt {n}", answer=f"word {n}") for n in range(4)])
        self.assertNotIn("Ready to revisit", self.menu.handle("/start"))
        with self.p.conn:
            self.p.conn.execute("UPDATE fsrs_cards SET reps=1, due_at='2000-01-01' WHERE word_id IN "
                                "(SELECT id FROM words WHERE language='nl')")
        self.assertIn("Now 5", self.p.progress())
        self.menu.handle("/hints")
        self.assertNotIn("Ready to revisit", self.menu.handle("/start"))
        self.menu.handle("/hints")
        self.assertIn("Ready to revisit", self.menu.handle("/start"))
        self.assertNotIn("Ready to revisit", self.menu.handle("/help"))

    def test_mixed_portable(self):
        for language in ("nl", "en"):
            p = open_profile(self, language)
            file = export(p, save_photo(p))
            self.assertFalse({"user_id", "id", "reps", "due_at"} & json.loads(file.data)["cards"][0].keys())
            target = open_profile(self, language)
            editor = SavedDeckEditor(target)
            new = editor.create("Copy", parse(file.data, language))
            self.assertCountEqual(json.loads(file.data)["cards"], json.loads(export(target, new).data)["cards"])

    def test_import_merge_cancel_and_collision(self):
        self.menu.handle("/import")
        self.assertIn("2 cards", self.menu.handle("home | Het huis\ncat | de kat\nkitty | DE KAT"))
        self.menu.handle("Cancel")
        self.assertEqual(self.p.collections(), [self.deck])
        self.menu.handle("/import")
        self.menu.handle("home | het huis\ncat | de kat")
        Menu(self.p).handle("Pets")
        self.menu = Menu(self.p)
        self.assertIn("het huis", self.menu.handle("/duplicates"))
        before = self.schedule()
        self.menu.handle("/merge")
        self.assertIn("2 cards", self.menu.handle("1 2"))
        self.assertIn("already exists", self.menu.handle("Pets"))
        self.menu.handle("Both")
        self.assertEqual(len(self.p.collections()), 3)
        self.assertEqual(self.schedule(), before)
        self.assertEqual(SavedDeckEditor(self.p).cards(self.deck)[0]["prompt"], "the house")

    def test_invalid_uploads(self):
        for data in (b"\xff", b"{}", b"bad", b'{"language":"en","format":"tutor-1"}', b"a"*1048577):
            with self.assertRaises(GenerationError):
                parse(data, "nl")
        self.assertEqual(parse(b"prompt\tanswer\nwater\thet water", "nl")[0]["answer"], "het water")
