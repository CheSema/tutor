import asyncio
import json
from datetime import datetime, timezone
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest import IsolatedAsyncioTestCase
from unittest.mock import AsyncMock, patch

from aiogram import Bot
from aiogram.client.session.base import BaseSession
from aiogram.exceptions import TelegramNetworkError
from aiogram.methods import SendChatAction, SendDocument, SendMessage
from aiogram.types import ReplyKeyboardMarkup, ReplyKeyboardRemove
from support import open_profile, photo_draft, run_inline, save_words

from vocab_tutor.admin.access import handle
from vocab_tutor.admin.notices import drain_approvals
from vocab_tutor.admin.registry import GuestAdmin, access_status
from vocab_tutor.decks.drafts import DeckDraft
from vocab_tutor.decks.editor import SavedDeckEditor
from vocab_tutor.interfaces.menu import Menu
from vocab_tutor.interfaces.telegram import make_dispatcher

PNG_FIXTURE = b"\x89PNG\r\n\x1a\nfixture"
PHOTO_SIZES = [
    {"file_id": "thumbnail", "file_unique_id": "small", "width": 80, "height": 80},
    {"file_id": "largest", "file_unique_id": "large", "width": 480, "height": 320},
]


class CapturedTelegram(BaseSession):
    def __init__(self):
        super().__init__()
        self.messages = []
        self.chat_actions = []
        self.typing_refreshed = asyncio.Event()

    async def close(self):
        pass

    async def make_request(self, bot, method, timeout=None):
        if isinstance(method, SendChatAction):
            self.chat_actions.append(method)
            if len(self.chat_actions) >= 2:
                self.typing_refreshed.set()
            return True
        if not isinstance(method, (SendMessage, SendDocument)):
            raise AssertionError(f"Unexpected Telegram method {type(method).__name__}")
        self.messages.append(method)

    async def stream_content(self, *args, **kwargs):
        raise AssertionError("Unexpected Telegram download")
        yield  # BaseSession expects an async generator.


class FixtureBot(Bot):
    def __init__(self, session):
        super().__init__("123456:unit-test-only", session=session)
        self.downloads = []

    async def download(self, photo, *, timeout):
        self.downloads.append(photo.file_id)
        return BytesIO(getattr(self, "file_data", PNG_FIXTURE))


class TelegramTests(IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.enterContext(patch("aiogram.dispatcher.event.handler.asyncio", SimpleNamespace(to_thread=run_inline)))
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.owner = open_profile(self, "en", user_id=101)
        self.guest_dir = self.root / "guests"
        self.admin = GuestAdmin(self.root / "management.sqlite3")
        self.addCleanup(self.admin.close)
        self.generate = AsyncMock(return_value=photo_draft("en"))
        self.generate_text = AsyncMock(return_value={
            "name": "Camping", "cards": [{"prompt": "фонарь", "answer": "lantern"}],
        })
        self.plan_edit = AsyncMock()
        self.reserve_edit = AsyncMock()
        generator = SimpleNamespace(
            generate_from_photo=self.generate, generate=self.generate_text,
            plan_saved_edit=self.plan_edit, reserve_generated_edit=self.reserve_edit,
        )
        self.dispatcher = make_dispatcher(Menu(self.owner), 101, self.guest_dir, generator, self.admin)
        self.addAsyncCleanup(self.dispatcher.fsm.close)
        self.telegram = CapturedTelegram()
        self.bot = FixtureBot(self.telegram)
        self.addAsyncCleanup(self.telegram.close)

    async def send(self, user_id, *, chat_type="private", **payload):
        self.telegram.messages.clear()
        self.telegram.chat_actions.clear()
        self.telegram.typing_refreshed.clear()
        await self.dispatcher.feed_raw_update(self.bot, {
            "update_id": 1,
            "message": {
                "message_id": 1,
                "date": datetime.now(timezone.utc),
                "chat": {"id": user_id, "type": chat_type},
                "from": {"id": user_id, "is_bot": False, "first_name": "Test"},
                **payload,
            },
        })
        return list(self.telegram.messages)

    async def test_deck_file_requires_explicit_import_and_confirmation(self):
        save_words(self.owner, "Trip", {"prompt": "поезд", "answer": "train"})
        original = self.owner.collections()
        await self.send(101, text="/export")
        sent, = await self.send(101, text="1")
        self.bot.file_data = sent.document.data
        doc = dict(file_id="file", file_unique_id="unique", file_size=len(self.bot.file_data),
                   file_name="tutor.json")
        await self.send(101, document=doc)
        await self.send(202, document=doc)
        await self.send(101, text="Импорт")
        await self.send(101, document=dict(doc, file_size=2000000))
        self.assertEqual(self.bot.downloads, [])
        preview, = await self.send(101, document=doc)
        self.assertIn("train", preview.text)
        self.assertEqual(self.bot.downloads, ["file"])
        self.assertEqual(self.owner.collections(), original)
        await self.send(101, text="Копия")
        self.assertIn(("My decks", "Копия"), self.owner.collections())
        self.generate.assert_not_awaited()

    async def test_hint_is_one_silent_reply(self):
        save_words(self.owner, "Test", *[dict(prompt=f"cue {i}", answer=f"word {i}") for i in range(5)])
        with self.owner.conn:
            self.owner.conn.execute("UPDATE fsrs_cards SET reps=1, due_at='2000-01-01'")
        first, = await self.send(101, text="/start")
        self.assertIn("К повторению готово", first.text)
        self.assertNotIn("/hints", first.text)
        self.assertTrue(first.disable_notification)
        second, = await self.send(101, text="/start")
        self.assertNotIn("К повторению готово", second.text)

    async def test_welcome_is_localized_and_start_resumes_current_question(self):
        reply, = await self.send(101, text="/start")
        self.assertIn("Привет! Я Тьютор.", reply.text)
        self.assertIn("dnk", reply.text)
        self.assertIsInstance(reply.reply_markup, ReplyKeyboardMarkup)

        question, = await self.send(101, text="/review")
        current, = await self.send(101, text="/start")
        self.assertEqual(current.text, question.text)
        self.assertTrue(question.reply_markup.one_time_keyboard)
        self.assertFalse(question.reply_markup.is_persistent)
        self.assertIsNone(current.reply_markup)

    async def test_training_keyboard_stays_available_without_resending_between_answers(self):
        await self.send(101, text="/review")
        for text in ("/help", "/progress", "/start"):
            reply, = await self.send(101, text=text)
            self.assertIsNone(reply.reply_markup)
        controls, = await self.send(101, text="/commands")
        self.assertTrue(controls.reply_markup.one_time_keyboard)
        self.assertEqual([b.text for b in controls.reply_markup.keyboard[0]], ["Не знаю", "Пауза", "Завершить"])
        revealed, = await self.send(101, text="Не знаю")
        self.assertIsNone(revealed.reply_markup)
        again, = await self.send(101, text="/help")
        self.assertIsNone(again.reply_markup)

    async def test_find_card_directly_from_home_in_both_courses(self):
        for language, label in (("en", "Найти"), ("nl", "Find card")):
            self.owner.choose_language(language)
            home, = await self.send(101, text="/start")
            self.assertEqual(home.reply_markup.keyboard[2][1].text, label)
            await self.send(101, text=label)
            self.assertTrue(Menu(self.owner).finding_card)
            await self.send(101, text="xyz")
            returned, = await self.send(101, text="/back")
            self.assertEqual(returned.reply_markup, home.reply_markup)

    async def test_deck_management_is_discoverable_from_home(self):
        save_words(self.owner, "Transport", {"prompt": "поезд", "answer": "train"})
        home, = await self.send(101, text="/start")
        self.assertEqual(
            [[button.text for button in row] for row in home.reply_markup.keyboard],
            [
                ["Повторить", "Глаголы", "Уроки"],
                ["Ошибки", "Практика", "Прогресс"],
                ["Колоды", "Найти", "Язык"],
            ],
        )
        management, = await self.send(101, text="Колоды")
        self.assertEqual(
            [[button.text for button in row] for row in management.reply_markup.keyboard],
            [["Создать", "Найти", "Править"],
             ["Импорт", "Экспорт", "Слияние"],
             ["Дубли", "Удалить", "Назад"]],
        )
        search, = await self.send(101, text="Найти")
        self.assertIn("слово, перевод", search.text)
        await self.send(101, text="Назад")
        choices, = await self.send(101, text="Править колоду")
        self.assertIn("Отправь номер колоды", choices.text)
        self.assertIn("Transport", choices.text)
        await self.send(101, text="Управление колодами")
        topic, = await self.send(101, text="Создать колоду")
        self.assertIn("Напиши тему", topic.text)

    async def test_rename_from_edit_keeps_the_original_deck_number(self):
        deck = save_words(self.owner, "Transport", {"prompt": "поезд", "answer": "train"})
        number = self.owner.collections().index(deck) + 1
        await self.send(101, text="Колоды")
        choices, = await self.send(101, text="Править")
        self.assertEqual(choices.reply_markup.keyboard[0][0].text, "Новое имя")
        await self.send(101, text="Новое имя")
        await self.send(101, text=f"{number} В пути")
        self.assertIn((deck[0], "В пути"), self.owner.collections())
        self.assertNotIn(deck, self.owner.collections())

    async def test_compact_navigation_keeps_old_commands_and_deletion_confirmation(self):
        deck = save_words(self.owner, "Transport", {"prompt": "поезд", "answer": "train"})
        await self.send(101, text="Управление колодами")
        await self.send(101, text="Удалить")
        prompt, = await self.send(101, text=str(self.owner.collections().index(deck) + 1))
        self.assertEqual(prompt.reply_markup.keyboard[0][0].text, "Подтвердить удаление")
        await self.send(101, text="Отмена")
        self.assertIn(deck, self.owner.collections())
        lessons, = await self.send(101, text="Уроки")
        self.assertIn("Transport", lessons.text)
        self.owner.choose_language("nl")
        await self.send(101, text="Back")
        decks, = await self.send(101, text="Decks")
        self.assertEqual([len(row) for row in decks.reply_markup.keyboard], [3, 3, 3])
        dupes, = await self.send(101, text="Dupes")
        self.assertIn("Repeated cards", dupes.text)
        old, = await self.send(101, text="Chapters & lessons")
        new, = await self.send(101, text="Lessons")
        self.assertEqual(old.text, new.text)

    async def test_find_shared_card_and_save_only_the_selected_deck(self):
        card = {"prompt": "велосипед", "answer": "bike"}
        first = save_words(self.owner, "City travel", card)
        second = save_words(self.owner, "Sport", card)
        editor = SavedDeckEditor(self.owner)
        word_id = editor.cards(first)[0]["id"]
        self.assertEqual(editor.cards(second)[0]["id"], word_id)

        results, = await self.send(101, text="Исправь карточку «велосипед»")
        self.assertIn("City travel", results.text)
        self.assertIn("Sport", results.text)
        await self.send(101, text="1")
        preview, = await self.send(101, text="| bicycle")
        self.assertIn("bicycle", preview.text)
        self.assertEqual(editor.cards(first)[0]["answer"], "bike")
        await self.send(101, text="Сохранить изменения")

        self.assertEqual(editor.cards(first)[0]["answer"], "bicycle")
        self.assertEqual(editor.cards(first)[0]["id"], word_id)
        self.assertEqual(editor.cards(second)[0]["answer"], "bike")
        self.plan_edit.assert_not_awaited()

    async def test_natural_card_edit_only_sends_selected_card_to_model(self):
        collection = save_words(
            self.owner, "Travel",
            {"prompt": "билет", "answer": "ticket"},
            {"prompt": "поезд", "answer": "train"},
        )
        await self.send(101, text="/fix train")
        await self.send(101, text="1")
        replacement = {"index": 1, "prompt": "поезд", "answer": "railway train"}
        self.plan_edit.return_value = {"replace": [replacement], "remove": [1]}
        rejected, = await self.send(101, text="Уточни, что поезд железнодорожный")
        self.assertIn("Опиши правку этой карточки", rejected.text)
        self.reserve_edit.assert_not_awaited()

        self.plan_edit.return_value = {"replace": [replacement]}
        preview, = await self.send(101, text="Уточни, что поезд железнодорожный")
        self.assertIn("railway train", preview.text)
        model_cards = self.plan_edit.await_args.args[2]["cards"]
        self.assertEqual([card["answer"] for card in model_cards], ["train"])
        await self.send(101, text="Сохранить изменения")
        self.assertEqual([card["answer"] for card in SavedDeckEditor(self.owner).cards(collection)],
                         ["ticket", "railway train"])

    async def test_button_approval_sends_one_notice_to_the_guest(self):
        await self.send(202, text="/start")
        self.telegram.messages.clear()
        await drain_approvals(self.admin, self.bot, self.guest_dir)
        self.assertEqual(self.telegram.messages, [])

        handle(self.admin, "tutor-access:approve:202", self.guest_dir)
        await drain_approvals(self.admin, self.bot, self.guest_dir)
        handle(self.admin, "tutor-access:approve:202", self.guest_dir)
        await drain_approvals(self.admin, self.bot, self.guest_dir)

        notice, = self.telegram.messages
        self.assertEqual(notice.chat_id, 202)
        self.assertIn("approved", notice.text)
        self.assertIn("/start", notice.text)

    async def test_tutor_approval_retries_delivery_and_respects_ban(self):
        await self.send(202, text="/start")
        await self.send(101, text="/approve 202")
        send_message = AsyncMock(side_effect=TelegramNetworkError(
            method=SendMessage(chat_id=202, text="test"), message="test network failure",
        ))
        with self.assertLogs("vocab_tutor.admin.notices", level="WARNING"):
            await drain_approvals(self.admin, SimpleNamespace(send_message=send_message), self.guest_dir)
        send_message.assert_awaited_once()

        self.admin.set_access(202, "ban")
        self.telegram.messages.clear()
        await drain_approvals(self.admin, self.bot, self.guest_dir)
        self.assertEqual(self.telegram.messages, [])

        self.admin.set_access(202, "unban")
        await drain_approvals(self.admin, self.bot, self.guest_dir)
        notice, = self.telegram.messages
        self.assertEqual(notice.chat_id, 202)

    async def test_correct_answer_keeps_input_keyboard_between_cards(self):
        deck = save_words(
            self.owner, "Keyboard practice",
            {"prompt": "дорожный атлас", "answer": "road atlas"},
            {"prompt": "походный фонарь", "answer": "camping lantern"},
        )
        await self.send(101, text="/chapters")
        deck_number = self.owner.collections().index(deck) + 1
        first, = await self.send(101, text=str(deck_number))
        self.assertTrue(first.reply_markup.one_time_keyboard)

        word = self.owner.store.get_word(self.owner.session.queue[0])
        next_card, = await self.send(101, text=word.term)
        self.assertIn("✓ Верно.  ◔", next_card.text)
        self.assertIn("2/10", next_card.text)
        self.assertIsNone(next_card.reply_markup)

        paused, = await self.send(101, text="Пауза")
        self.assertTrue(paused.reply_markup.one_time_keyboard)
        self.assertEqual(paused.reply_markup.keyboard[0][0].text, "Продолжить")
        self.assertIn("/resume", paused.text)
        controls, = await self.send(101, text="/commands")
        self.assertEqual(controls.reply_markup.keyboard[0][0].text, "Продолжить")
        resumed, = await self.send(101, text="Продолжить")
        self.assertTrue(resumed.reply_markup.one_time_keyboard)
        self.assertEqual(resumed.reply_markup.keyboard[0][0].text, "Не знаю")

        word = self.owner.store.get_word(self.owner.session.queue[0])
        summary, = await self.send(101, text=word.term)
        self.assertIn("Подход завершён", summary.text)
        self.assertIsInstance(summary.reply_markup, ReplyKeyboardMarkup)
        self.assertEqual(summary.reply_markup.keyboard[0][0].text, "Повторить")

    async def test_wrong_article_and_correction_keep_input_keyboard(self):
        self.owner.choose_language("nl")
        deck = save_words(
            self.owner, "Article practice",
            {"prompt": "the island", "answer": "het eiland"},
            {"prompt": "the windmill", "answer": "de windmolen"},
        )
        await self.send(101, text="/chapters")
        deck_number = self.owner.collections().index(deck) + 1
        first, = await self.send(101, text=str(deck_number))
        self.assertIn("the island", first.text)
        self.assertTrue(first.reply_markup.one_time_keyboard)

        followup, = await self.send(101, text="eiland")
        self.assertIn("What’s the article?", followup.text)
        self.assertIsNone(followup.reply_markup)

        mistake, = await self.send(101, text="de")
        self.assertIn("Use het", mistake.text)
        self.assertTrue(mistake.text.splitlines()[0].endswith("  ○"))
        self.assertIsNone(mistake.reply_markup)

        corrected, = await self.send(101, text="het eiland")
        self.assertIn("the windmill", corrected.text)
        self.assertIsNone(corrected.reply_markup)

        revealed, = await self.send(101, text="/show")
        self.assertIn("Answer: de windmolen.", revealed.text)
        self.assertIsNone(revealed.reply_markup)

        summary, = await self.send(101, text="de windmolen")
        self.assertIn("Session complete", summary.text)
        self.assertIsInstance(summary.reply_markup, ReplyKeyboardMarkup)

    async def test_guest_requires_approval_and_gets_a_separate_profile(self):
        reply, = await self.send(202, photo=PHOTO_SIZES, caption="/start")
        self.assertIn("request access", reply.text)
        self.assertIsNone(self.admin.get(202))
        self.assertEqual(self.bot.downloads, [])

        reply, = await self.send(202, text="/start")
        self.assertEqual(access_status(self.admin.get(202)), "pending")
        self.assertIn("waiting for approval", reply.text)
        self.assertIsInstance(reply.reply_markup, ReplyKeyboardRemove)
        profile = self.guest_dir / "202.sqlite3"
        self.assertFalse(profile.exists())

        self.admin.set_access(202, "approve")
        reply, = await self.send(202, text="/start")
        self.assertIn("Hi! I’m Tutor.", reply.text)
        self.assertTrue(profile.is_file())
        self.assertIsNone(self.owner.session)

        self.admin.set_access(202, "ban")
        reply, = await self.send(202, text="/start")
        self.assertIn("disabled", reply.text)
        self.assertIsInstance(reply.reply_markup, ReplyKeyboardRemove)

    async def test_photo_uses_largest_version_only_in_deck_workflow(self):
        reply, = await self.send(101, photo=PHOTO_SIZES, caption="Lesson 7")
        self.assertIn("«Создать»", reply.text)
        self.assertEqual(self.bot.downloads, [])

        await self.send(101, text="/make_deck")
        reply, = await self.send(101, photo=PHOTO_SIZES, caption="Lesson 7")
        self.assertIn("camping lantern", reply.text)
        self.assertEqual(self.bot.downloads, ["largest"])
        self.generate.assert_awaited_once_with(101, "en", PNG_FIXTURE, "image/png", "Lesson 7")

        await self.send(101, photo=PHOTO_SIZES)
        self.assertEqual(self.bot.downloads, ["largest"])

    async def test_show_draft_replaces_language_and_displays_all_current_cards(self):
        self.owner.choose_language("nl")
        await self.send(101, text="/make_deck")
        first, = await self.send(101, text="Camping")
        buttons = [button.text for row in first.reply_markup.keyboard for button in row]
        self.assertEqual(buttons, ["Save deck", "Edit draft", "Cancel", "Show draft"])

        drafts = DeckDraft(self.owner)
        current = {"name": "Edited draft", "cards": [
            {"prompt": f"Current prompt {i} " + "detail " * 8, "answer": f"Current answer {i}"}
            for i in range(60)
        ]}
        drafts.set("nl", current)
        for command in ("Покажи черновик.", "Show draft"):
            with self.subTest(command=command):
                replies = await self.send(101, text=command)
                self.assertGreater(len(replies), 1)
                preview = "\n".join(reply.text for reply in replies)
                self.assertIn("Edited draft", preview)
                self.assertIn("Current answer 59", preview)
                self.assertNotIn("lantern", preview)
                self.assertEqual(self.telegram.chat_actions, [])
        self.generate_text.assert_awaited_once()
        self.assertEqual(json.loads(drafts.load()["draft"]), current)

    async def test_show_draft_displays_unsaved_changes_to_a_saved_set(self):
        deck = save_words(self.owner, "Travel", {"answer": "ticket", "prompt": "билет"})
        editor = SavedDeckEditor(self.owner)
        drafts = DeckDraft(self.owner)
        draft = editor.manual(editor.open(deck, []), "add расписание | timetable")
        drafts.set("en", draft)

        reply, = await self.send(101, text="Показать черновик")

        buttons = [button.text for row in reply.reply_markup.keyboard for button in row]
        self.assertIn("Показать черновик", buttons)
        self.assertIn("timetable", reply.text)
        self.assertEqual([card["answer"] for card in editor.cards(deck)], ["ticket"])
        self.assertEqual(json.loads(drafts.load()["draft"]), draft)
        self.assertEqual(self.telegram.chat_actions, [])

    async def test_ai_work_refreshes_typing_until_the_reply(self):
        async def generate_after_typing(*args, **kwargs):
            await asyncio.wait_for(self.telegram.typing_refreshed.wait(), timeout=1)
            self.assertEqual(self.telegram.messages, [])
            return {"name": "Camping", "cards": [{"prompt": "фонарь", "answer": "lantern"}]}

        self.generate_text.side_effect = generate_after_typing
        self.generate.side_effect = generate_after_typing
        requests = ({"text": "Camping"}, {"photo": PHOTO_SIZES, "caption": "Camping"})
        for request in requests:
            with self.subTest(request=request):
                await self.send(101, text="/make_deck")
                self.assertEqual(self.telegram.chat_actions, [])
                with patch("vocab_tutor.interfaces.telegram.TYPING_INTERVAL", 0.01):
                    reply, = await self.send(101, **request)
                    self.assertIn("lantern", reply.text)
                    actions = self.telegram.chat_actions.copy()
                    self.assertGreaterEqual(len(actions), 2)
                    self.assertTrue(all(action.chat_id == 101 and action.action == "typing" for action in actions))
                    await asyncio.sleep(0.03)
                    self.assertEqual(self.telegram.chat_actions, actions)
                await self.send(101, text="/cancel")

    async def test_owner_and_guest_use_the_configured_generator(self):
        await self.send(101, text="/make_deck")
        reply, = await self.send(101, text="Camping")
        self.assertIn("lantern", reply.text)
        self.generate_text.assert_awaited_once_with(101, "en", "Camping", interpret_request=True)

        await self.send(202, text="/start")
        self.admin.set_access(202, "approve")
        await self.send(202, text="/start")
        await self.send(202, text="/make_deck")
        reply, = await self.send(202, text="Camping")
        self.assertIn("lantern", reply.text)
        self.assertEqual(self.generate_text.await_count, 2)
        self.assertEqual(self.generate_text.await_args.args[0], 202)

    async def test_group_messages_are_ignored(self):
        replies = await self.send(101, chat_type="group", text="/start")
        self.assertEqual(replies, [])

    async def test_owner_receives_request_directly_and_can_inspect_registry(self):
        from vocab_tutor.admin.notices import drain_owner

        await self.send(202, text="/start")
        self.telegram.messages.clear()
        sender = AsyncMock(side_effect=TimeoutError)
        with self.assertRaises(TimeoutError):
            await drain_owner(self.admin, SimpleNamespace(send_message=sender), 101)
        for _ in range(2):
            await drain_owner(self.admin, self.bot, 101)
        notice, = self.telegram.messages
        self.assertEqual(notice.chat_id, 101)
        buttons = notice.reply_markup.inline_keyboard[0]
        self.assertEqual(buttons[0].callback_data, "tutor-access:approve:202")
        users, = await self.send(101, text="/users")
        self.assertIn("ID 202", users.text)
        denied, = await self.send(202, text="/users")
        self.assertNotIn("ID 202", denied.text)
