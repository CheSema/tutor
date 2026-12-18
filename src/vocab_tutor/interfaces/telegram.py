"""Telegram routing, guest access and message delivery for Tutor."""

from __future__ import annotations

import asyncio
import re
import sqlite3
from contextlib import asynccontextmanager, closing, suppress
from functools import partial
from html import escape
from pathlib import Path
from typing import TYPE_CHECKING

from vocab_tutor.admin.access import handle
from vocab_tutor.admin.notices import notify
from vocab_tutor.admin.registry import GuestAdmin, access_card, access_status, display_label
from vocab_tutor.config import external_notices
from vocab_tutor.decks.drafts import DeckDraft
from vocab_tutor.decks.formats import GenerationError
from vocab_tutor.decks.starter import guest_language, register_guest
from vocab_tutor.decks.transfer import LIMIT, DeckFile
from vocab_tutor.interfaces.dialog import compose_photo_reply, compose_reply
from vocab_tutor.interfaces.menu import DECK_BUTTONS, DECK_ROWS, Menu
from vocab_tutor.interfaces.transfer import IMPORT, upload
from vocab_tutor.languages.dutch.verbs import additional_tenses, conjugation_card
from vocab_tutor.languages.verbs import VerbFeedback, dutch_verb_for_card
from vocab_tutor.locales.messages import WELCOME_INTRO, button, say
from vocab_tutor.profile import Profile

if TYPE_CHECKING:
    from vocab_tutor.ai.generator import DeckGenerator

TYPING_INTERVAL = 4


def make_dispatcher(
    menu: Menu, owner_id: int, guest_dir: Path | None = None,
    generator: DeckGenerator | None = None, admin: GuestAdmin | None = None,
):
    from aiogram import Dispatcher, F, Router
    from aiogram.exceptions import TelegramAPIError, TelegramBadRequest
    from aiogram.fsm.storage.memory import SimpleEventIsolation
    from aiogram.types import (
        BufferedInputFile,
        CallbackQuery,
        InlineKeyboardButton,
        InlineKeyboardMarkup,
        KeyboardButton,
        Message,
        ReplyKeyboardMarkup,
        ReplyKeyboardRemove,
    )

    router = Router()
    # Guest profiles are reopened on each update. Track the keyboard per private chat.
    typing_chats = set()

    @asynccontextmanager
    async def show_typing(message: Message):
        async def refresh():
            while True:
                with suppress(TelegramAPIError):
                    await message.bot.send_chat_action(chat_id=message.chat.id, action="typing")
                await asyncio.sleep(TYPING_INTERVAL)

        task = asyncio.create_task(refresh())
        try:
            yield
        finally:
            task.cancel()
            with suppress(asyncio.CancelledError):
                await task

    async def download_photo(message: Message):
        photo = message.photo[-1]
        limit = 8 * 1024 * 1024
        if photo.file_size is not None and photo.file_size > limit:
            raise GenerationError("Send a smaller photo of the vocabulary list.")
        try:
            stream = await message.bot.download(photo, timeout=15)
        except (TelegramAPIError, OSError, TimeoutError):
            raise GenerationError("The photo could not be opened. Please send it again.") from None
        image = stream.getvalue() if stream is not None else b""
        if len(image) > limit:
            raise GenerationError("Send a smaller photo of the vocabulary list.")
        if image.startswith(b"\xff\xd8\xff"):
            return image, "image/jpeg"
        if image.startswith(b"\x89PNG\r\n\x1a\n"):
            return image, "image/png"
        raise GenerationError("The photo could not be opened. Please send it again.")

    async def response(current: Menu, text: str | None, message: Message):
        session = current.profile.review.session
        command = current.command(text or "")
        typing_status = partial(show_typing, message)
        if text is None and message.document:
            doc = message.document
            if current.selection != [IMPORT] or session or DeckDraft(current.profile).load():
                reply = current.text("Choose Import before sending a deck.")
            elif (not doc.file_size or doc.file_size > LIMIT
                  or not (doc.file_name or "").lower().endswith((".tsv", ".json"))):
                reply = current.text("Send a .tsv or .json file up to 1 MiB.")
            else:
                try:
                    file = await message.bot.download(doc, timeout=20)
                    reply = upload(current, file.getvalue())
                except (TelegramAPIError, OSError, TimeoutError):
                    reply = current.text("Download failed. Please try again.")
            buttons = current.buttons()
        elif text is None and message.photo:
            reply, buttons = await compose_photo_reply(
                current, message.caption or "", generator, lambda: download_photo(message),
                typing_status=typing_status,
            )
        else:
            reply, buttons = await compose_reply(
                current, text or "", generator, message.answer, typing_status=typing_status,
            )
        if isinstance(reply, VerbFeedback):
            more = None
            if reply.more_tenses_id is not None:
                more = InlineKeyboardMarkup(inline_keyboard=[[
                    InlineKeyboardButton(text="All tenses", callback_data=f"verb:tenses:{reply.more_tenses_id}"),
                ]])
            await message.answer(reply.card_text(html=True), parse_mode="HTML", reply_markup=more)
            reply = reply.continuation
        chat = message.chat.id
        training = current.profile.session is not None
        if training and command != "/commands":
            if chat in typing_chats and session is not None:
                return reply, None
            typing_chats.add(chat)
            return reply, ReplyKeyboardRemove()
        typing_chats.discard(chat)
        language = current.profile.study_language
        rows = DECK_ROWS if buttons == DECK_BUTTONS else [buttons[i:i + 3] for i in range(0, len(buttons), 3)]
        markup = ReplyKeyboardMarkup(
            keyboard=[[KeyboardButton(text=button(language, name)) for name in row] for row in rows],
            resize_keyboard=True,
            one_time_keyboard=True if training else None,
        )
        return reply, markup

    async def owner_action(message: Message):
        if admin is None:
            return False
        command, _, target = message.text.strip().partition(" ")
        command = command.split("@", 1)[0].casefold()
        if command == "/start" and re.fullmatch(r"ban_\d{1,15}", target):
            command, target = "/ban", target[4:]
        if command in {"/users", "/stats", "/profile"}:
            page = target.strip() or ("1" if command != "/profile" else "")
            result = handle(admin, f"tutor-info:{command[1:]}:{page}", guest_dir)
            await message.answer(result or "Проверь номер страницы или ID гостя.")
            return True
        if command not in {"/approve", "/ban", "/unban"}:
            return False
        target = target.strip()
        row = admin.get(int(target)) if re.fullmatch(r"[0-9]{1,15}", target) else None
        if row is None:
            await message.answer(f"Укажи ID гостя. Пример: {command} 123456.")
        elif command in {"/approve", "/unban"}:
            updated = admin.set_access(row["id"], command[1:])
            await message.answer(access_card(updated)["text"])
        elif row["banned"]:
            await message.answer(f"Уже заблокирован: {display_label(row)}")
        else:
            buttons = InlineKeyboardMarkup(inline_keyboard=[[
                InlineKeyboardButton(text="Заблокировать", callback_data=f"ban:{row['id']}"),
            ]])
            await message.answer(f"Заблокировать доступ к Tutor?\n{display_label(row)}",
                                 reply_markup=buttons)
        return True

    @router.callback_query(F.data.startswith("tutor-access:"))
    async def on_access(callback: CallbackQuery) -> None:
        message = callback.message
        if (admin is None or callback.from_user.id != owner_id or not isinstance(message, Message)
                or message.chat.type != "private" or message.chat.id != owner_id):
            await callback.answer("Недоступно.", show_alert=True)
            return
        card = handle(admin, callback.data, guest_dir)
        if not card:
            await callback.answer("Пользователь не найден.", show_alert=True)
            return
        await callback.answer()
        buttons = [InlineKeyboardButton(**item) for item in card["buttons"]]
        await message.edit_text(card["text"], reply_markup=InlineKeyboardMarkup(inline_keyboard=[buttons]))

    @router.callback_query(F.data.regexp(r"^ban:[0-9]{1,15}$"))
    async def on_ban(callback: CallbackQuery) -> None:
        if (admin is None or callback.from_user.id != owner_id or not callback.message
                or callback.message.chat.type != "private" or callback.message.chat.id != owner_id):
            await callback.answer("Недоступно.", show_alert=True)
            return
        target = int(callback.data.split(":", 1)[1])
        if target == owner_id or admin.set_access(target, "ban") is None:
            await callback.answer("Пользователь не найден.", show_alert=True)
            return
        await callback.answer("Доступ заблокирован.")
        await callback.message.edit_text(f"Доступ к Tutor заблокирован. ID {target}.")

    @router.callback_query(F.data.regexp(r"^verb:tenses:[1-9][0-9]{0,18}$"))
    async def on_verb_tenses(callback: CallbackQuery) -> None:
        message = callback.message
        user_id = callback.from_user.id
        word_id = int(callback.data.rsplit(":", 1)[1])
        if (not isinstance(message, Message) or not message.text or message.chat.type != "private" or message.chat.id != user_id
                or not message.from_user or message.from_user.id != callback.bot.id or word_id >= 2**63):
            await callback.answer("This card is unavailable.", show_alert=True)
            return
        if user_id == owner_id:
            verb = dutch_verb_for_card(menu.profile.conn, menu.profile.user_id, word_id)
        else:
            row = admin.get(user_id) if admin is not None else None
            path = guest_dir / f"{user_id}.sqlite3" if guest_dir is not None else None
            if row is None or access_status(row) != "approved" or path is None or not path.is_file():
                await callback.answer("This card is unavailable.", show_alert=True)
                return
            with closing(sqlite3.connect(f"{path.resolve().as_uri()}?mode=ro", uri=True)) as conn:
                verb = dutch_verb_for_card(conn, user_id, word_id)
        if verb is None:
            await callback.answer("This verb is unavailable.", show_alert=True)
            return

        extra = additional_tenses(verb, html=True)
        answer = escape(message.text.partition("\n\n")[0])
        expanded = f"{answer}\n\n{conjugation_card(verb, html=True)}\n\n{extra}"
        await callback.answer()
        try:
            await message.edit_text(expanded, parse_mode="HTML", reply_markup=None)
        except TelegramBadRequest as exc:
            if "message is not modified" not in str(exc).casefold():
                await message.reply(extra, parse_mode="HTML")

    @router.message(F.chat.type == "private", F.from_user, F.text | F.photo | F.document)
    async def on_text(message: Message) -> None:
        user_id = message.from_user.id
        if message.from_user.is_bot or message.chat.id != user_id:
            return
        if user_id == owner_id:
            if message.text and await owner_action(message):
                return
            reply, markup = await response(menu, message.text, message)
        elif guest_dir is not None and admin is not None:
            row = admin.get(user_id)
            first_request = row is None
            if first_request:
                parts = (message.text or "").strip().split(maxsplit=1)
                if not parts or parts[0].split("@", 1)[0].lower() != "/start":
                    await message.answer("Send /start to request access to Tutor.")
                    return
            row = admin.observe(user_id, message.from_user.full_name, message.from_user.username)
            status = access_status(row)
            path = guest_dir / f"{user_id}.sqlite3"
            if status != "approved":
                reason = "Your access to this bot has been disabled." if status == "blocked" else (
                    "Your request is waiting for approval. After approval, send /start to begin."
                )
                language = guest_language(path, user_id)
                reply = say(language, reason)
                if first_request and status == "pending":
                    reply = f"{say(language, WELCOME_INTRO)}\n\n{reply}"
                await message.answer(reply, reply_markup=ReplyKeyboardRemove())
                return

            first_visit = not path.is_file()
            if first_visit:
                register_guest(path, user_id)

            guest = Profile(path, user_id)
            try:
                reply, markup = await response(
                    Menu(guest), "/start" if first_visit else message.text, message,
                )
            finally:
                guest.close()
        else:
            return
        if isinstance(reply, DeckFile):
            await message.answer_document(BufferedInputFile(reply.data, filename="tutor.json"), reply_markup=markup)
            return
        while len(reply) > 3700:
            breakpoint = reply.rfind("\n", 0, 3700)
            if breakpoint <= 0:
                breakpoint = 3700
            await message.answer(reply[:breakpoint])
            reply = reply[breakpoint:].lstrip("\n")
        await message.answer(reply, reply_markup=markup, disable_notification=True if reply.endswith("/hints") else None)

    dispatcher = Dispatcher(events_isolation=SimpleEventIsolation())
    dispatcher.include_router(router)
    return dispatcher


async def run_telegram(
    menu: Menu, owner_id: int, token: str, guest_dir: Path | None = None,
    generator: DeckGenerator | None = None,
) -> None:
    from aiogram import Bot

    admin = GuestAdmin(guest_dir.parent / "management.sqlite3") if guest_dir is not None else None
    try:
        if admin is not None:
            admin.import_existing(guest_dir)
        async with Bot(token=token) as bot:
            dispatcher = make_dispatcher(menu, owner_id, guest_dir, generator, admin)
            worker = None
            if admin is not None and not external_notices():
                worker = asyncio.create_task(notify(admin, bot, owner_id, guest_dir))
            try:
                await dispatcher.start_polling(bot, close_bot_session=False)
            finally:
                if worker:
                    worker.cancel()
                    with suppress(asyncio.CancelledError):
                        await worker
    finally:
        if admin is not None:
            admin.close()
