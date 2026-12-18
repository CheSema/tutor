"""Manage a single Dutch deck without changing review history."""

from __future__ import annotations

import argparse
import json

from vocab_tutor.config import deck_settings
from vocab_tutor.core.answers import SKILL
from vocab_tutor.core.text import normalized
from vocab_tutor.profile import Profile


class DeckEditor:
    def __init__(self, profile: Profile):
        self.profile = profile
        self.conn = profile.conn

    def cards(self, collection=None):
        rows = self.conn.execute(
            """SELECT w.id, w.translation AS prompt, w.term AS answer,
                      p.source, p.unit, p.locator
               FROM words w JOIN pilot_sources p ON w.id = p.word_id
               WHERE w.user_id = ? AND w.language = 'nl'
               ORDER BY w.id, p.source, p.unit, p.locator""",
            (self.profile.user_id,),
        )
        return [
            dict(row) for row in rows
            if collection is None or (row["source"], row["unit"]) == collection
        ]

    def _word(self, word_id):
        word = self.profile.store.get_word(word_id)
        if not word or word.user_id != self.profile.user_id or word.language != "nl":
            raise ValueError(f"No card with ID {word_id}")
        if not self.conn.execute(
            "SELECT 1 FROM pilot_sources WHERE word_id = ?", (word_id,),
        ).fetchone():
            raise ValueError(f"No deck card with ID {word_id}")
        return word

    def _attach(self, word_id, source, unit, locator):
        self.conn.execute(
            "INSERT OR IGNORE INTO pilot_sources VALUES (?, ?, ?, ?)",
            (word_id, source, unit, locator),
        )

    def add(self, answer, prompt, source, unit, locator):
        with self.conn:
            self.conn.execute("BEGIN IMMEDIATE")
            if self.profile.store.find_word(self.profile.user_id, "nl", answer):
                raise ValueError("Answer already exists. Use attach or edit with its card ID.")
            word = self.profile.store.add_word(
                self.profile.user_id, "nl", answer, prompt, initial_skill=SKILL, commit=False,
            )
            self._attach(word.id, source, unit, locator)
        return word.id

    def edit(self, word_id, answer, prompt):
        with self.conn:
            self.conn.execute("BEGIN IMMEDIATE")
            word = self._word(word_id)
            if answer is not None:
                other = self.profile.store.find_word(self.profile.user_id, "nl", answer)
                if other and other.id != word_id:
                    raise ValueError("Another card already has that answer.")
            self.conn.execute(
                "UPDATE words SET term = ?, translation = ? WHERE id = ?",
                (answer or word.term, prompt or word.translation, word_id),
            )

    def attach(self, word_id, source, unit, locator):
        with self.conn:
            self.conn.execute("BEGIN IMMEDIATE")
            self._word(word_id)
            self._attach(word_id, source, unit, locator)

    def detach(self, word_id, source, unit):
        with self.conn:
            self.conn.execute("BEGIN IMMEDIATE")
            self._word(word_id)
            remaining = self.conn.execute(
                "SELECT 1 FROM pilot_sources WHERE word_id = ? AND (source != ? OR unit != ?)",
                (word_id, source, unit),
            ).fetchone()
            if not remaining:
                raise ValueError("The card must belong to at least one set. Attach it first.")
            return self.conn.execute(
                "DELETE FROM pilot_sources WHERE word_id = ? AND source = ? AND unit = ?",
                (word_id, source, unit),
            ).rowcount

    def rename_set(self, source, unit, new_source, new_unit):
        with self.conn:
            self.conn.execute("BEGIN IMMEDIATE")
            if (new_source, new_unit) in self.profile.collections("nl"):
                raise ValueError("The destination set already exists.")
            changed = self.conn.execute(
                """UPDATE pilot_sources SET source = ?, unit = ?
                   WHERE source = ? AND unit = ? AND word_id IN
                       (SELECT id FROM words WHERE user_id = ? AND language = 'nl')""",
                (new_source, new_unit, source, unit, self.profile.user_id),
            ).rowcount
            if not changed:
                raise ValueError("The source set does not exist.")
            return changed


def nonempty(text):
    if not normalized(text) or len(text) > 500:
        raise argparse.ArgumentTypeError("Enter nonempty text (up to 500 characters).")
    return text.strip()


def parser_for_editor():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="action", required=True)
    commands.add_parser("sets", help="List sets")
    listing = commands.add_parser("list", help="List cards and their stable IDs")
    listing.add_argument("--set", nargs=2, metavar=("SOURCE", "UNIT"), type=nonempty)
    listing.add_argument("--id", type=int)
    add = commands.add_parser("add", help="Add a card, creating the set if needed")
    add.add_argument("--answer", required=True, type=nonempty)
    add.add_argument("--prompt", required=True, type=nonempty)
    edit = commands.add_parser("edit", help="Edit a card, preserving its progress")
    edit.add_argument("id", type=int)
    edit.add_argument("--answer", type=nonempty)
    edit.add_argument("--prompt", type=nonempty)
    attach = commands.add_parser("attach", help="Add a card to another set")
    attach.add_argument("id", type=int)
    detach = commands.add_parser("detach", help="Remove a set membership")
    detach.add_argument("id", type=int)
    for command in (add, attach, detach):
        command.add_argument("--set", nargs=2, required=True, metavar=("SOURCE", "UNIT"),
                             type=nonempty)
    for command in (add, attach):
        command.add_argument("--locator", type=nonempty)
    rename = commands.add_parser("rename-set", help="Rename a set and keep its cards")
    rename.add_argument("--from", dest="old", nargs=2, required=True, type=nonempty)
    rename.add_argument("--to", dest="new", nargs=2, required=True, type=nonempty)
    return parser


def main():
    parser = parser_for_editor()
    args = parser.parse_args()
    try:
        file, owner = deck_settings()
    except ValueError as exc:
        parser.error(str(exc))
    if not file.is_file():
        parser.exit(1, "The Dutch deck database does not exist.\n")
    profile = Profile(file, owner)
    editor = DeckEditor(profile)
    try:
        if args.action == "sets":
            result = [dict(source=source, unit=unit) for source, unit in profile.collections("nl")]
        elif args.action == "list":
            collection = tuple(args.set) if args.set else None
            result = [row for row in editor.cards(collection)
                      if args.id is None or row["id"] == args.id]
        elif args.action == "add":
            result = {"id": editor.add(args.answer, args.prompt, *args.set, args.locator or "")}
        elif args.action == "edit":
            if args.answer is None and args.prompt is None:
                raise ValueError("Provide --answer, --prompt, or both.")
            editor.edit(args.id, args.answer, args.prompt)
            result = {"updated": args.id}
        elif args.action == "attach":
            editor.attach(args.id, *args.set, args.locator or "")
            result = {"attached": args.id}
        elif args.action == "detach":
            result = {"removed_links": editor.detach(args.id, *args.set)}
        else:
            result = {"updated_links": editor.rename_set(*args.old, *args.new)}
        print(json.dumps(result, ensure_ascii=False, indent=2))
    except ValueError as exc:
        parser.exit(2, f"{exc}\n")
    finally:
        profile.close()


if __name__ == "__main__":
    main()
