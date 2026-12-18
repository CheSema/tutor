from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

from support import open_profile, save_words

from vocab_tutor.decks.drafts import DeckDraft
from vocab_tutor.decks.editor import SavedDeckEditor
from vocab_tutor.profile import Profile
from vocab_tutor.storage.cards import review_card, save_card_override


class CardStorageTests(TestCase):
    def test_scoped_wording_is_shared_by_the_editor_and_review(self):
        profile = open_profile(self, "en")
        source = save_words(profile, "Vocabulary", {
            "prompt": "дорожный атлас", "answer": "road atlas", "example": "I have a road atlas.",
        })
        card = profile.store.find_word(1, "en", "road atlas")
        editor = SavedDeckEditor(profile)
        draft = editor.apply(editor.open(source, []), {"replace": [{
            "index": 1, "prompt": "карта дорог", "answer": "road map", "example": "This is a road map.",
        }]})
        draft = editor.manual(draft, "варианты 1 route map")
        editor.save(draft, DeckDraft(profile))
        with profile.conn:
            profile.conn.execute("INSERT INTO pilot_sources VALUES (?, ?, ?, ?)", (card.id, *source, "42"))

        edited, = editor.cards(source)
        self.assertEqual((edited["prompt"], edited["answer"], edited["variants"]), ("карта дорог", "road map", ["route map"]))
        self.assertEqual(review_card(profile.conn, card.id, None)["prompt"], edited["prompt"])
        self.assertEqual(review_card(profile.conn, card.id, source)["example"], "This is a road map.")
        self.assertIn("карта дорог", profile.start(source))
        self.assertIn("✓ Верно.", profile.answer("route map"))

        other = save_words(profile, "Other", {"prompt": "дорожный атлас", "answer": "road atlas"})
        global_card = review_card(profile.conn, card.id, None)
        self.assertEqual((global_card["prompt"], global_card["answer"], global_card["variants"], global_card["example"]),
                         ("дорожный атлас", "road atlas", None, "I have a road atlas."))
        self.assertEqual(review_card(profile.conn, card.id, other)["answer"], "road atlas")

    def test_number_prompt_is_scoped_to_the_number_collection(self):
        profile = open_profile(self, "nl")
        words = save_words(profile, "Vocabulary", {"prompt": "two", "answer": "twee", "example": "Ik heb twee boeken."})
        DeckDraft(profile).save("nl", {
            "name": "Digits", "number_drill": True, "cards": [{"prompt": "2", "answer": "twee"}],
        })
        numbers = ("Numbers", "Digits")
        word = profile.store.find_word(1, "nl", "twee")
        self.assertEqual(review_card(profile.conn, word.id, None)["prompt"], "two")
        self.assertEqual(review_card(profile.conn, word.id, words)["prompt"], "two")
        number, = SavedDeckEditor(profile).cards(numbers)
        self.assertEqual(number["prompt"], "2")
        self.assertIn(" · 2", profile.start(numbers))
        self.assertIn("Ik heb twee boeken.", profile.answer("dnk"))

    def test_import_keeps_existing_wording_and_its_own_variants(self):
        profile = open_profile(self, "en")
        deck = save_words(profile, "Vocabulary", {"prompt": "дорожный атлас", "answer": "road atlas"})
        word = profile.store.find_word(1, "en", "road atlas")
        with profile.conn:
            save_card_override(profile.conn, word.id, deck, "карта дорог", "road map", ["route map"])
            save_card_override(profile.conn, word.id, deck, "путеводитель", "guidebook", ["tour guide"], replace=False)
        card, = SavedDeckEditor(profile).cards(deck)
        self.assertEqual((card["answer"], card["variants"]), ("road map", ["route map"]))

    def test_adding_views_preserves_a_saved_draft_and_review_history(self):
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "profile.sqlite3"
            with closing(Profile(path)) as profile:
                profile.choose_language("en")
                deck = save_words(profile, "Vocabulary", {"prompt": "дорожный атлас", "answer": "road atlas"})
                profile.start(deck)
                profile.answer("dnk")
                profile.answer("road atlas")
                editor = SavedDeckEditor(profile)
                draft = editor.manual(editor.open(deck, []), "варианты 1 route atlas")
                DeckDraft(profile).set("en", draft)
                word_id = profile.store.find_word(1, "en", "road atlas").id
                schedule = profile.store.get_word(word_id).due_at
                with profile.conn:
                    profile.conn.execute("DROP VIEW pilot_deck_cards")
                    profile.conn.execute("DROP VIEW pilot_card_defaults")

            with closing(Profile(path)) as migrated:
                self.assertEqual(migrated.store.get_word(word_id).due_at, schedule)
                self.assertEqual(migrated.conn.execute("SELECT COUNT(*) FROM review_log").fetchone()[0], 1)
                editor = SavedDeckEditor(migrated)
                editor.save(draft, DeckDraft(migrated))
                self.assertEqual(editor.cards(deck)[0]["variants"], ["route atlas"])
