from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

from vocab_tutor.deck_drafts import DeckDraft
from vocab_tutor.dutch_pilot import DutchPilot
from vocab_tutor.saved_decks import SavedDeckEditor
from vocab_tutor.set_cards import review_card, save_card_override

from support import open_profile, save_words


class CardStorageTests(TestCase):
    def test_scoped_wording_is_shared_by_the_editor_and_review(self):
        pilot = open_profile(self, "en")
        source = save_words(pilot, "Vocabulary", {
            "prompt": "дорожный атлас", "answer": "road atlas", "example": "I have a road atlas.",
        })
        card = pilot.store.find_word(1, "en", "road atlas")
        editor = SavedDeckEditor(pilot)
        draft = editor.apply(editor.open(source, []), {"replace": [{
            "index": 1, "prompt": "карта дорог", "answer": "road map", "example": "This is a road map.",
        }]})
        draft = editor.manual(draft, "варианты 1 route map")
        editor.save(draft, DeckDraft(pilot))
        with pilot.conn:
            pilot.conn.execute("INSERT INTO pilot_sources VALUES (?, ?, ?, ?)", (card.id, *source, "42"))

        edited, = editor.cards(source)
        self.assertEqual((edited["prompt"], edited["answer"], edited["variants"]), ("карта дорог", "road map", ["route map"]))
        self.assertEqual(review_card(pilot.conn, card.id, None)["prompt"], edited["prompt"])
        self.assertEqual(review_card(pilot.conn, card.id, source)["example"], "This is a road map.")
        self.assertIn("карта дорог", pilot.start(source))
        self.assertIn("✓ Верно.", pilot.answer("route map"))

        other = save_words(pilot, "Other", {"prompt": "дорожный атлас", "answer": "road atlas"})
        global_card = review_card(pilot.conn, card.id, None)
        self.assertEqual((global_card["prompt"], global_card["answer"], global_card["variants"], global_card["example"]),
                         ("дорожный атлас", "road atlas", None, "I have a road atlas."))
        self.assertEqual(review_card(pilot.conn, card.id, other)["answer"], "road atlas")

    def test_number_prompt_is_scoped_to_the_number_collection(self):
        pilot = open_profile(self, "nl")
        words = save_words(pilot, "Vocabulary", {"prompt": "two", "answer": "twee", "example": "Ik heb twee boeken."})
        DeckDraft(pilot).save("nl", {
            "name": "Digits", "number_drill": True, "cards": [{"prompt": "2", "answer": "twee"}],
        })
        numbers = ("Numbers", "Digits")
        word = pilot.store.find_word(1, "nl", "twee")
        self.assertEqual(review_card(pilot.conn, word.id, None)["prompt"], "two")
        self.assertEqual(review_card(pilot.conn, word.id, words)["prompt"], "two")
        number, = SavedDeckEditor(pilot).cards(numbers)
        self.assertEqual(number["prompt"], "2")
        self.assertIn(" · 2", pilot.start(numbers))
        self.assertIn("Ik heb twee boeken.", pilot.answer("dnk"))

    def test_import_keeps_existing_wording_and_its_own_variants(self):
        pilot = open_profile(self, "en")
        deck = save_words(pilot, "Vocabulary", {"prompt": "дорожный атлас", "answer": "road atlas"})
        word = pilot.store.find_word(1, "en", "road atlas")
        with pilot.conn:
            save_card_override(pilot.conn, word.id, deck, "карта дорог", "road map", ["route map"])
            save_card_override(pilot.conn, word.id, deck, "путеводитель", "guidebook", ["tour guide"], replace=False)
        card, = SavedDeckEditor(pilot).cards(deck)
        self.assertEqual((card["answer"], card["variants"]), ("road map", ["route map"]))

    def test_adding_views_preserves_a_saved_draft_and_review_history(self):
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "profile.sqlite3"
            with closing(DutchPilot(path)) as pilot:
                pilot.choose_language("en")
                deck = save_words(pilot, "Vocabulary", {"prompt": "дорожный атлас", "answer": "road atlas"})
                pilot.start(deck)
                pilot.answer("dnk")
                pilot.answer("road atlas")
                editor = SavedDeckEditor(pilot)
                draft = editor.manual(editor.open(deck, []), "варианты 1 route atlas")
                DeckDraft(pilot).set("en", draft)
                word_id = pilot.store.find_word(1, "en", "road atlas").id
                schedule = pilot.store.get_word(word_id).due_at
                with pilot.conn:
                    pilot.conn.execute("DROP VIEW pilot_deck_cards")
                    pilot.conn.execute("DROP VIEW pilot_card_defaults")

            with closing(DutchPilot(path)) as migrated:
                self.assertEqual(migrated.store.get_word(word_id).due_at, schedule)
                self.assertEqual(migrated.conn.execute("SELECT COUNT(*) FROM review_log").fetchone()[0], 1)
                editor = SavedDeckEditor(migrated)
                editor.save(draft, DeckDraft(migrated))
                self.assertEqual(editor.cards(deck)[0]["variants"], ["route atlas"])
