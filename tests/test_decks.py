import json
from types import SimpleNamespace
from unittest import IsolatedAsyncioTestCase, TestCase
from unittest.mock import AsyncMock, call, patch

from support import open_profile, photo_draft, save_photo, save_words

from vocab_tutor.ai.generator import CHECK_SAVED_ENTRIES, EDIT_DONE, FILTER_SAVED_ENTRIES
from vocab_tutor.decks.drafts import DeckDraft
from vocab_tutor.decks.editor import SavedDeckEditor
from vocab_tutor.decks.formats import GenerationError, validate_photo_deck
from vocab_tutor.interfaces.dialog import compose_photo_reply, compose_reply, revise_saved_deck
from vocab_tutor.interfaces.menu import Menu
from vocab_tutor.languages.verbs import VERB_DECK_SOURCE, verb_language


class DeckTests(TestCase):
    def test_saving_photo_creates_one_mixed_deck(self):
        for language, size in (("en", 6), ("nl", 5)):
            with self.subTest(language=language):
                profile = open_profile(self, language)
                deck = save_photo(profile)
                self.assertIn(deck, profile.collections())
                self.assertNotIn((VERB_DECK_SOURCE, deck[1]), profile.collections())
                cards = SavedDeckEditor(profile).cards(deck)
                self.assertEqual(len(cards), size)
                self.assertEqual({card["language"] for card in cards}, {language, verb_language(language)})
                example = photo_draft(language)["photo_verbs"][0]["examples"][0]["sentence"]
                self.assertTrue(any(example in card["prompt"] for card in cards))

    def test_saving_mixed_draft_rolls_back_if_verb_save_fails(self):
        profile = open_profile(self, "en")
        drafts = DeckDraft(profile)
        draft = photo_draft("en")
        drafts.set("en", draft)
        with patch.object(profile.decks, "save_verb_set", side_effect=RuntimeError("fixture failure")):
            with self.assertRaisesRegex(RuntimeError, "fixture failure"):
                drafts.save("en", draft)

        self.assertIsNone(profile.store.find_word(1, "en", "camping lantern"))
        self.assertNotIn(("AI decks", draft["name"]), profile.collections())
        self.assertIsNotNone(drafts.load()["draft"])

    def test_copy_and_rename_keep_identity_examples_and_alternatives(self):
        profile = open_profile(self, "en")
        source = save_photo(profile)
        destination = save_words(profile, "Destination", {"answer": "road atlas", "prompt": "дорожный атлас"})
        editor = SavedDeckEditor(profile)
        drafts = DeckDraft(profile)
        past_number, past = next(
            (number, card) for number, card in enumerate(editor.cards(source), 1) if card["key"] == "write:past"
        )
        source_edit = editor.manual(editor.open(source, []), f"варианты {past_number} did write")
        editor.save(source_edit, drafts)
        copied = editor.manual(editor.open(destination, [source]), f"copy 1 {past_number}")
        renamed = editor.apply(copied, {"name": "Renamed"})
        editor.save(renamed, drafts)
        final_deck = (destination[0], "Renamed")
        copied_card = next(card for card in editor.cards(final_deck) if card["id"] == past["id"])
        self.assertEqual(copied_card["prompt"], past["prompt"])
        self.assertEqual(copied_card["variants"], ["did write"])

        editor.delete(final_deck, editor.open(final_deck, [])["snapshot"])
        self.assertFalse(editor.cards(final_deck))
        self.assertEqual(editor.cards(source)[past_number - 1]["id"], past["id"])
        self.assertEqual(profile.conn.execute("PRAGMA foreign_key_check").fetchall(), [])

    def test_old_verb_deck_accepts_a_word_card(self):
        profile = open_profile(self, "nl")
        source = (VERB_DECK_SOURCE, "Old lesson")
        with profile.conn:
            profile.decks.save_verb_set("nl", source[1], photo_draft("nl")["photo_verbs"])
        editor = SavedDeckEditor(profile)
        draft = editor.manual(editor.open(source, []), "add the island | het eiland")
        editor.save(draft, DeckDraft(profile))
        self.assertEqual({card["language"] for card in editor.cards(source)}, {"nl", "nl-verbs"})

    def test_stale_edit_does_not_replace_a_newer_saved_edit(self):
        profile = open_profile(self, "en")
        deck = save_words(profile, "Concurrent", {"answer": "road atlas", "prompt": "дорожный атлас"})
        editor = SavedDeckEditor(profile)
        drafts = DeckDraft(profile)
        initial = editor.open(deck, [])
        first = editor.manual(initial, "варианты 1 route atlas")
        second = editor.manual(initial, "варианты 1 street atlas")
        editor.save(first, drafts)
        with self.assertRaises(GenerationError):
            editor.save(second, drafts)
        self.assertEqual(editor.cards(deck)[0]["variants"], ["route atlas"])


class DeckDialogTests(IsolatedAsyncioTestCase):
    async def test_question_about_new_entries_reports_matches_without_changing_the_draft(self):
        profile = open_profile(self, "nl")
        saved = {"answer": "de fiets", "prompt": "the bicycle"}
        save_words(profile, "Transport", saved)
        draft = {"name": "Travel", "cards": [saved, {"answer": "de kajak", "prompt": "the kayak"}]}
        drafts = DeckDraft(profile)
        drafts.set("nl", draft)
        generator = SimpleNamespace(revise=AsyncMock(return_value=CHECK_SAVED_ENTRIES))

        reply, buttons = await compose_reply(
            Menu(profile), "Это все новые слова? Тут нет повторов?", generator, AsyncMock(),
        )

        self.assertIn("Already in your other decks: 1 of 2. New: 1.", reply)
        self.assertIn("de fiets", reply)
        self.assertIn("Save deck", buttons)
        self.assertEqual(json.loads(drafts.load()["draft"]), draft)

    async def test_model_filters_a_fully_duplicate_draft_then_finishes(self):
        profile = open_profile(self, "nl")
        drafts = DeckDraft(profile)
        save_photo(profile)
        decks = profile.collections()
        draft = {"name": "Common words", "cards": [
            {"prompt": "the island", "answer": "Het eiland!"},
            {"prompt": "to get up", "answer": "opstaan"},
        ]}
        drafts.set("nl", draft)
        filtered = {**draft, "cards": []}
        generator = SimpleNamespace(revise=AsyncMock(side_effect=[FILTER_SAVED_ENTRIES, filtered]))
        instruction = "Убери те что уже есть у меня в колодах."

        reply, buttons = await compose_reply(Menu(profile), instruction, generator, AsyncMock())

        self.assertEqual(generator.revise.await_args_list, [
            call(1, "nl", draft, instruction, allow_saved_filter=True),
            call(1, "nl", filtered, instruction, filtered_count=2),
        ])
        self.assertIn("All 2 entries are already in your decks.", reply)
        self.assertEqual(buttons, ("Cancel", "Language"))
        self.assertIsNone(drafts.load()["draft"])
        self.assertEqual(profile.collections(), decks)

    async def test_removing_saved_entries_keeps_new_photo_cards_and_unlinked_words(self):
        profile = open_profile(self, "nl")
        drafts = DeckDraft(profile)
        save_photo(profile)
        new_word = {"answer": "de kajak", "prompt": "the kayak"}
        profile.store.add_word(profile.user_id, "nl", new_word["answer"], new_word["prompt"])
        draft = photo_draft("nl")
        draft["cards"].append(new_word)
        drafts.set("nl", draft)
        menu = Menu(profile)

        filtered = {**draft, "cards": [new_word], "photo_verbs": []}
        generator = SimpleNamespace(revise=AsyncMock(side_effect=[FILTER_SAVED_ENTRIES, filtered]))
        reply, _ = await compose_reply(menu, "Remove the ones already in my decks", generator, AsyncMock())

        self.assertIn("Removed 2 entries already in your decks.", reply)
        remaining = json.loads(drafts.load()["draft"])
        self.assertEqual(remaining["cards"], [new_word])
        self.assertEqual(remaining["photo_verbs"], [])
        self.assertEqual(remaining["uncertain"], draft["uncertain"])
        generator.revise.side_effect = [FILTER_SAVED_ENTRIES, remaining]
        repeat, _ = await compose_reply(menu, "Remove the ones already in my decks", generator, AsyncMock())
        self.assertIn("None of these entries are already in your decks.", repeat)
        self.assertEqual(json.loads(drafts.load()["draft"]), remaining)

    async def test_plain_photo_edit_does_not_run_the_filter(self):
        profile = open_profile(self, "nl")
        save_photo(profile)
        draft = photo_draft("nl")
        draft["cards"].insert(0, {"prompt": "the kayak", "answer": "de kajak"})
        DeckDraft(profile).set("nl", draft)
        generator = SimpleNamespace(revise=AsyncMock(return_value={**draft, "name": "New name"}))
        instruction = "Rename this draft and consider which entries are already in my decks."

        with patch.object(DeckDraft, "without_saved_entries", side_effect=AssertionError("Unexpected lookup")):
            await compose_reply(Menu(profile), instruction, generator, AsyncMock())

        generator.revise.assert_awaited_once_with(
            profile.user_id, "nl", draft, instruction, allow_saved_filter=True,
        )

    async def test_saved_edit_filters_other_set_memberships_and_stages_the_remaining_edit(self):
        profile = open_profile(self, "nl")
        bike = {"prompt": "the bike", "answer": "de fiets"}
        book = {"prompt": "the book", "answer": "het boek"}
        window = {"prompt": "the window", "answer": "het raam"}
        target = save_words(profile, "Target", bike, book)
        other = save_words(profile, "Other", book, window)
        editor = SavedDeckEditor(profile)
        draft = editor.manual(editor.open(target, [other]), "add the window | het raam")
        generator = SimpleNamespace(plan_saved_edit=AsyncMock(side_effect=[FILTER_SAVED_ENTRIES, EDIT_DONE]))
        instruction = "Remove the entries that are already in other decks."

        revised = await revise_saved_deck(editor, generator, draft, instruction)

        generator.plan_saved_edit.assert_awaited_with(
            profile.user_id, "nl", revised, instruction, filtered_count=2,
        )
        self.assertEqual([card["answer"] for card in revised["cards"]], ["de fiets"])
        self.assertEqual([card["answer"] for card in editor.cards(target)], ["de fiets", "het boek"])

    async def test_failed_continuation_does_not_write_the_filtered_draft(self):
        profile = open_profile(self, "nl")
        drafts = DeckDraft(profile)
        save_photo(profile)
        draft = photo_draft("nl")
        drafts.set("nl", draft)
        generator = SimpleNamespace(revise=AsyncMock(side_effect=[FILTER_SAVED_ENTRIES, GenerationError("Fixture failure")]))

        reply, _ = await compose_reply(Menu(profile), "Remove the ones already in my decks", generator, AsyncMock())

        self.assertEqual(reply, "Fixture failure")
        self.assertEqual(json.loads(drafts.load()["draft"]), draft)

    async def test_photo_is_downloaded_only_after_make_deck_and_cancel_discards_it(self):
        profile = open_profile(self, "en")
        menu = Menu(profile)
        draft = validate_photo_deck(photo_draft("en"), "en")
        generate = AsyncMock(return_value=draft)
        generator = SimpleNamespace(generate_from_photo=generate)
        download = AsyncMock(return_value=(b"fixture photo", "image/jpeg"))

        await compose_photo_reply(menu, "Lesson 7", generator, download)
        download.assert_not_awaited()
        await compose_reply(menu, "/make_deck", generator, AsyncMock())
        preview, buttons = await compose_photo_reply(menu, "Lesson 7", generator, download)
        generate.assert_awaited_once_with(1, "en", b"fixture photo", "image/jpeg", "Lesson 7")
        self.assertIn("I wrote her a message yesterday.", preview)
        self.assertIn("Строка 3", preview)
        self.assertIn("Save deck", buttons)
        self.assertIsNone(profile.store.find_word(1, "en", "camping lantern"))

        await compose_photo_reply(menu, "Second photo", generator, download)
        download.assert_awaited_once()
        await compose_reply(menu, "/cancel", generator, AsyncMock())
        self.assertIsNone(DeckDraft(profile).load())
        self.assertNotIn(("AI decks", draft["name"]), profile.collections())

    async def test_saved_deck_edit_adds_words_and_verb_forms_to_same_deck(self):
        profile = open_profile(self, "en")
        deck = save_words(profile, "Edited lesson", {"answer": "road atlas", "prompt": "дорожный атлас"})
        editor = SavedDeckEditor(profile)
        patch_result = {
            "copy": [],
            "add": [{"answer": "compass rose", "prompt": "роза ветров"}],
            "add_verbs": [photo_draft("en")["photo_verbs"][0]],
        }
        generator = SimpleNamespace(plan_saved_edit=AsyncMock(return_value=patch_result), reserve_generated_edit=AsyncMock())
        draft = await revise_saved_deck(editor, generator, editor.open(deck, []), "Add another word and a verb")
        generator.reserve_generated_edit.assert_awaited_once_with(profile.user_id)
        editor.save(draft, DeckDraft(profile))
        cards = editor.cards(deck)
        self.assertEqual(len(cards), 7)
        self.assertIn("write:past", {card["key"] for card in cards})
        self.assertIn("compass rose", {card["answer"] for card in cards})
        self.assertNotIn((VERB_DECK_SOURCE, deck[1]), profile.collections())
