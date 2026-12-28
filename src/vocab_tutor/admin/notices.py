"""Summarize practice and deliver Telegram notices for Tutor."""

from __future__ import annotations

import argparse
import asyncio
import logging
import sqlite3
from collections import Counter
from contextlib import closing
from datetime import timezone
from pathlib import Path

from vocab_tutor.admin.registry import (
    ACCESS_LABELS,
    GuestAdmin,
    access_card,
    access_status,
    display_label,
    reporting_window,
    utc_now,
)
from vocab_tutor.decks.starter import guest_language
from vocab_tutor.locales.messages import say

LOGGER = logging.getLogger(__name__)


def attempts(path: Path, first: str, last: str):
    if not path.is_file():
        return {}
    with closing(sqlite3.connect(f"{path.resolve().as_uri()}?mode=ro", uri=True)) as db:
        return dict(db.execute(
            """SELECT w.language, COUNT(*) FROM review_log r
               JOIN words w ON w.id = r.word_id
               WHERE r.reviewed_at >= ? AND r.reviewed_at < ? GROUP BY w.language""",
            (first, last),
        ))


def weekly_pages(admin, owner_path, guest_dir, start, end):
    first, last = (value.astimezone(timezone.utc).isoformat() for value in (start, end))
    names = {"nl": "NL", "en": "EN", "nl-verbs": "глаголы NL", "en-verbs": "глаголы EN"}
    header = f"Tutor · за неделю\n{start:%d.%m %H:%M} — {end:%d.%m %H:%M} · Амстердам"
    total = Counter()
    active = joined = 0
    lines = []
    users = admin.conn.execute("SELECT * FROM guests ORDER BY id").fetchall()
    active_ids = {
        row[0] for row in admin.conn.execute(
            "SELECT user_id FROM guest_activity WHERE report_date = ?", (end.date().isoformat(),),
        )
    }
    owner_counts = attempts(owner_path, first, last)

    def describe(counts):
        if not counts:
            return "0 ответов"
        modes = ", ".join(f"{names.get(key, key)} {value}" for key, value in counts.items())
        number = sum(counts.values())
        ending = "ответов"
        if not 11 <= number % 100 <= 14:
            if number % 10 == 1:
                ending = "ответ"
            elif 2 <= number % 10 <= 4:
                ending = "ответа"
        return f"{number} {ending} ({modes})"

    total.update(owner_counts)
    lines.append(f"Владелец — {describe(owner_counts)}")
    for row in users:
        counts = attempts(guest_dir / f"{row['id']}.sqlite3", first, last)
        new = bool(row["joined_at"] and first <= row["joined_at"] < last)
        seen = row["id"] in active_ids or bool(row["last_seen"] and first <= row["last_seen"] < last)
        joined += new
        if not (counts or new or seen):
            continue
        active += 1
        total.update(counts)
        badge = (" · новый" if new else "") + f" · {ACCESS_LABELS[access_status(row)]}"
        lines.append(f"{display_label(row)} — {describe(counts)}{badge}")

    summary = f"Гостей с активностью: {active} · новых: {joined} · всего ответов: {sum(total.values())}"
    pages, current = [], f"{header}\n{summary}"
    for line in lines:
        if len(current) + len(line) > 3600:
            pages.append(current)
            current = header
        current += "\n" + line
    return pages + [current]


def enqueue_weekly(admin: GuestAdmin, owner: Path, guest_dir: Path, now=None):
    start, end = reporting_window(now)
    key = f"weekly:{end.date()}:"
    if admin.conn.execute("SELECT 1 FROM notices WHERE key LIKE ?", (key + "%",)).fetchone():
        return
    pages = weekly_pages(admin, owner, guest_dir, start, end)
    with admin.conn:
        admin.conn.executemany(
            "INSERT OR IGNORE INTO notices(key,body) VALUES (?,?)",
            [(key + str(i), page) for i, page in enumerate(pages, 1)],
        )


async def drain_owner(admin, bot, owner_id):
    from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup

    rows = admin.conn.execute(
        "SELECT key,body,ban_user FROM notices WHERE sent_at IS NULL ORDER BY rowid LIMIT 20"
    ).fetchall()
    for row in rows:
        body, markup = row["body"], None
        if row["ban_user"] is not None:
            card = access_card(admin.get(row["ban_user"]))
            body = card["text"]
            markup = InlineKeyboardMarkup(inline_keyboard=[
                [InlineKeyboardButton(**button) for button in card["buttons"]]
            ])
        await bot.send_message(owner_id, body, reply_markup=markup, request_timeout=8)
        with admin.conn:
            admin.conn.execute("UPDATE notices SET sent_at=? WHERE key=?", (utc_now(), row["key"]))


async def notify(admin, bot, owner_id, guest_dir):
    from aiogram.exceptions import TelegramAPIError

    while True:
        try:
            await drain_approvals(admin, bot, guest_dir)
            await drain_owner(admin, bot, owner_id)
        except (TelegramAPIError, OSError, TimeoutError, sqlite3.Error) as exc:
            LOGGER.warning("Notification delivery will retry: %s", type(exc).__name__)
        await asyncio.sleep(30)


def pending_approvals(admin: GuestAdmin):
    return admin.conn.execute(
        """SELECT a.user_id FROM approval_notices a JOIN guests g ON g.id = a.user_id
           WHERE g.banned=0 AND g.approved=1 ORDER BY a.queued_at LIMIT 5"""
    ).fetchall()


async def drain_approvals(admin: GuestAdmin, bot, guest_dir: Path):
    from aiogram.exceptions import (
        TelegramAPIError,
        TelegramBadRequest,
        TelegramForbiddenError,
        TelegramRetryAfter,
    )

    for (user_id,) in pending_approvals(admin):
        if access_status(admin.get(user_id)) != "approved":
            continue
        language = guest_language(guest_dir / f"{user_id}.sqlite3", user_id)
        text = say(language, "Your Tutor request was approved. Send /start to begin.")
        try:
            await bot.send_message(user_id, text, request_timeout=8)
        except (TelegramBadRequest, TelegramForbiddenError) as exc:
            LOGGER.warning("Tutor could not deliver an approval notice: %s", type(exc).__name__)
        except TelegramRetryAfter:
            LOGGER.warning("Tutor approval notices remain queued: Telegram rate limit")
            return
        except (TelegramAPIError, OSError, TimeoutError) as exc:
            LOGGER.warning("Tutor approval notice remains queued: %s", type(exc).__name__)
            continue
        with admin.conn:
            admin.conn.execute("DELETE FROM approval_notices WHERE user_id=?", (user_id,))


def main():
    parser = argparse.ArgumentParser(description="Queue a weekly summary for the running bot.")
    parser.add_argument("--db", type=Path, required=True)
    parser.add_argument("--guest-dir", type=Path, required=True)
    args = parser.parse_args()
    with closing(GuestAdmin(args.guest_dir.parent / "management.sqlite3")) as admin:
        enqueue_weekly(admin, args.db, args.guest_dir)


if __name__ == "__main__":
    main()
