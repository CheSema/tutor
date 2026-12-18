"""Publish the selected Dutch starter decks and install them once per profile."""

import argparse
import json
import os
import sqlite3
from contextlib import closing
from pathlib import Path
from tempfile import NamedTemporaryFile

from vocab_tutor.core.answers import SKILL
from vocab_tutor.core.text import normalized
from vocab_tutor.decks.examples import fill_word_example
from vocab_tutor.profile import Profile
from vocab_tutor.storage.cards import save_card_override

CATALOG_NAME = "starter-decks.json"
CATALOG_VERSION = "nl-shared-v1"
SHARED_SOURCE = "Shared"
LEGACY_VERSION = "nl-nederlands-in-gang-v1"
NUMBERS = ("Numbers", "Numbers 0–30 and more")
VERBS = ("Starter", "Dutch verbs")


def read_catalog(path):
    catalog = json.loads(path.read_text(encoding="utf-8"))
    if catalog["version"] not in (CATALOG_VERSION, LEGACY_VERSION) or not catalog["cards"]:
        raise ValueError("Invalid starter deck catalog.")
    return catalog


def collect_catalog(conn, owner_id, source=SHARED_SOURCE):
    cards = []
    for row in conn.execute(
        """SELECT source, unit, locator, answer, prompt, example, variants
           FROM pilot_deck_cards
           WHERE user_id = ? AND language = 'nl' AND (source = ? OR (source = ? AND unit = ?))
           ORDER BY source, unit, id, locator""",
        (owner_id, source, *NUMBERS),
    ):
        card = dict(row)
        card["variants"] = json.loads(card["variants"]) if card["variants"] else []
        cards.append(card)
    if not cards:
        raise ValueError("No shared cards found.")
    return {"version": CATALOG_VERSION, "cards": cards}


def write_catalog(path, catalog):
    with NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent, delete=False) as handle:
        temporary = Path(handle.name)
        try:
            json.dump(catalog, handle, ensure_ascii=False)
            handle.write("\n")
            handle.flush()
            os.fsync(handle.fileno())
            handle.close()
            os.replace(temporary, path)
        finally:
            temporary.unlink(missing_ok=True)


def install_starter_decks(profile, catalog):
    conn = profile.conn
    with conn:
        conn.execute("BEGIN IMMEDIATE")
        inserted = conn.execute(
            "INSERT OR IGNORE INTO pilot_starter_catalogs VALUES (?, ?)", (profile.user_id, catalog["version"]),
        ).rowcount
        if not inserted:
            return False

        by_answer = {}
        for row in conn.execute(
            "SELECT id, term, translation FROM words WHERE user_id = ? AND language = 'nl' ORDER BY id",
            (profile.user_id,),
        ):
            by_answer.setdefault(normalized(row["term"]), tuple(row))

        for card in catalog["cards"]:
            answer, prompt = card["answer"], card["prompt"]
            key = normalized(answer)
            word = by_answer.get(key)
            if word is None:
                saved = profile.store.add_word(
                    profile.user_id, "nl", answer, prompt, example=card["example"],
                    initial_skill=SKILL, commit=False, check_duplicate=False,
                )
                word = by_answer[key] = (saved.id, saved.term, saved.translation)
            word_id, original_answer, original_prompt = word
            membership = (word_id, card["source"], card["unit"])
            conn.execute("INSERT OR IGNORE INTO pilot_sources VALUES (?, ?, ?, ?)", (*membership, card["locator"]))
            if card["source"] == NUMBERS[0]:
                conn.execute("INSERT OR IGNORE INTO pilot_numeric_prompts VALUES (?, ?)", (word_id, prompt))

            if card["variants"] or (answer, prompt) != (original_answer, original_prompt):
                save_card_override(conn, word_id, membership[1:], prompt, answer, card["variants"], replace=False)
            if card["example"]:
                fill_word_example(conn, word_id, prompt, answer, card["example"])
        profile.decks.add_starter_verbs("nl", VERBS)
    return True


def backup_profiles(profiles, directory):
    directory.mkdir(mode=0o700, parents=True)
    for path, _ in profiles:
        backup_path = directory / path.name
        with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)) as source, closing(
            sqlite3.connect(backup_path)
        ) as backup:
            source.backup(backup)
        backup_path.chmod(0o600)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("operation", choices=("publish", "install"))
    parser.add_argument("--db", type=Path, required=True)
    parser.add_argument("--guest-dir", type=Path, required=True)
    parser.add_argument("--backup-dir", type=Path)
    parser.add_argument("--source", default=SHARED_SOURCE, help="Name of the source shared with guests.")
    args = parser.parse_args()
    catalog_path = args.guest_dir.parent / CATALOG_NAME
    with closing(sqlite3.connect(args.db.resolve().as_uri() + "?mode=ro", uri=True)) as conn:
        conn.row_factory = sqlite3.Row
        owners = conn.execute(
            """SELECT DISTINCT w.user_id FROM words w JOIN pilot_sources p ON p.word_id = w.id
               WHERE w.language = 'nl' AND p.source = ?""",
            (args.source,),
        ).fetchall()
        if len(owners) != 1:
            parser.error("The selected source must identify one owner in the supplied database.")
        owner_id = owners[0][0]
        if args.operation == "publish":
            catalog = collect_catalog(conn, owner_id, args.source)

    if args.operation == "publish":
        write_catalog(catalog_path, catalog)
        sets = {(card["source"], card["unit"]) for card in catalog["cards"]}
        print(f"Published {len(sets)} word and number sets ({len(catalog['cards'])} memberships).")
        return

    if args.backup_dir is None:
        parser.error("--backup-dir is required when installing into existing profiles.")
    catalog = read_catalog(catalog_path)
    profiles = [(args.db, owner_id), *(
        (file, int(file.stem)) for file in sorted(args.guest_dir.glob("*.sqlite3"))
        if file.stem.isascii() and file.stem.isdecimal() and not file.is_symlink()
    )]
    backup_profiles(profiles, args.backup_dir)
    with closing(Profile(args.db, owner_id)) as owner, owner.conn:
        owner.conn.execute("BEGIN IMMEDIATE")
        owner.decks.add_starter_verbs("nl", VERBS)
    installed = 0
    for path, user_id in profiles[1:]:
        with closing(Profile(path, user_id)) as profile:
            installed += install_starter_decks(profile, catalog)
    print(f"Existing guest profiles upgraded: {installed}/{len(profiles) - 1}. Owner verb set linked.")


if __name__ == "__main__":
    main()
