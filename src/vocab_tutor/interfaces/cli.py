"""Practice Dutch and English in the terminal or on Telegram."""

from __future__ import annotations

import argparse
import asyncio
import os
from pathlib import Path

from vocab_tutor.ai.generator import DeckGenerator
from vocab_tutor.decks.starter import seed_words
from vocab_tutor.interfaces.menu import Menu
from vocab_tutor.interfaces.telegram import run_telegram
from vocab_tutor.profile import Profile


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", type=Path, default=Path("pilot.sqlite3"))
    decks = parser.add_mutually_exclusive_group()
    decks.add_argument("--deck", type=Path, help="Import a Dutch TSV deck.")
    parser.add_argument("--telegram", action="store_true")
    parser.add_argument("--guest-dir", type=Path,
                        help="Enable separate decks for other Telegram users in this directory.")
    decks.add_argument("--existing-deck", action="store_true",
                        help="Use the database deck without importing the bundled starter.")
    args = parser.parse_args()
    owner_id = 1
    token = ""
    if args.telegram:
        raw_owner = os.getenv("PILOT_TELEGRAM_USER_ID", "")
        token = os.getenv("TELEGRAM_BOT_TOKEN", "")
        if not raw_owner.isdecimal() or len(raw_owner) > 15 or int(raw_owner) == 0 or not token:
            parser.error("--telegram requires PILOT_TELEGRAM_USER_ID and TELEGRAM_BOT_TOKEN")
        owner_id = int(raw_owner)
    args.db.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    if args.guest_dir:
        args.guest_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
    profile = Profile(args.db, owner_id)
    try:
        if profile.conn.execute("SELECT 1 FROM words WHERE user_id != ? LIMIT 1", (owner_id,)).fetchone():
            parser.error("This profile belongs to another user. Choose a separate --db.")
        if args.deck:
            profile.decks.import_deck(args.deck)
        elif not args.existing_deck and not profile.conn.execute("SELECT 1 FROM words LIMIT 1").fetchone():
            seed_words(profile)
        profile.decks.seed_verbs()
        menu = Menu(profile)
        if args.telegram:
            key = os.getenv("PILOT_OPENAI_API_KEY")
            provider = os.getenv("PILOT_AI_PROVIDER", "openai")
            if provider not in {"openai", "openrouter"}:
                parser.error("PILOT_AI_PROVIDER must be openai or openrouter")
            usage = args.db.with_name("ai-usage.sqlite3")
            generator = DeckGenerator.from_environment(key, usage, provider) if key else None
            asyncio.run(run_telegram(menu, owner_id, token, args.guest_dir, generator))
            return
        print(menu.handle("/help"))
        print(menu.text("Type /quit to exit."))
        while True:
            try:
                reply = input("\n> ")
            except (EOFError, KeyboardInterrupt):
                print()
                break
            if reply.strip().casefold() == "/quit":
                break
            print(menu.handle(reply))
    finally:
        profile.close()


if __name__ == "__main__":
    main()
