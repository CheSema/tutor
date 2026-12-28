"""Optional external delivery via a private Unix socket and a scheduled worker."""

import asyncio
import json
import os
import socket
import sys
from contextlib import closing

from vocab_tutor.admin.notices import drain_approvals, enqueue_weekly
from vocab_tutor.admin.notices import main as queue_report
from vocab_tutor.admin.notices import pending_approvals
from vocab_tutor.admin.registry import GuestAdmin, access_card, utc_now
from vocab_tutor.config import external_notices, state_directory


def relay(path, card):
    with socket.socket(socket.AF_UNIX) as channel:
        channel.settimeout(20)
        channel.connect(path)
        channel.sendall(json.dumps(card, ensure_ascii=False).encode() + b"\n")
        with channel.makefile("rb") as response:
            if response.readline(20) != b"OK\n":
                raise RuntimeError("The notification relay did not confirm delivery.")


def drain(admin, path):
    rows = admin.conn.execute(
        "SELECT key,body,ban_user FROM notices WHERE sent_at IS NULL ORDER BY rowid LIMIT 20"
    ).fetchall()
    for row in rows:
        guest = admin.get(row["ban_user"]) if row["ban_user"] is not None else None
        card = access_card(guest) if guest is not None else {"text": row["body"], "buttons": []}
        relay(path, card)
        with admin.conn:
            admin.conn.execute("UPDATE notices SET sent_at=? WHERE key=?", (utc_now(), row["key"]))


async def approvals(admin, directory):
    from aiogram import Bot

    async with Bot(os.environ["TELEGRAM_BOT_TOKEN"]).context() as bot:
        await drain_approvals(admin, bot, directory)


def main():
    if sys.argv[1:] not in (["drain"], ["weekly"]):
        return queue_report()
    if not external_notices():
        raise SystemExit("Set TUTOR_NOTICE_MODE=external in the bot and the workers.")
    state = state_directory()
    with closing(GuestAdmin(state / "management.sqlite3")) as admin:
        if sys.argv[1] == "weekly":
            enqueue_weekly(admin, state / "pilot.sqlite3", state / "users")
        else:
            try:
                if pending_approvals(admin):
                    asyncio.run(approvals(admin, state / "users"))
            finally:
                drain(admin, os.environ["TUTOR_NOTICE_SOCKET"])


if __name__ == "__main__":
    main()
