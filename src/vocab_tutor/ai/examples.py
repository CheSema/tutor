"""Fill missing vocabulary examples off the Telegram request path."""

import argparse
import os
import sqlite3
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from itertools import batched
from pathlib import Path

from vocab_tutor.ai.generator import DeckGenerator, GenerationError
from vocab_tutor.decks.examples import WORD_EXAMPLE_SCHEMA, fill_word_example

BATCH_SIZE = 36


def connect(path):
    conn = sqlite3.connect(path.as_uri() + "?mode=rw", timeout=15, uri=True)
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def pending_examples(paths):
    targets = defaultdict(list)
    for path in paths:
        with closing(connect(path)) as conn:
            conn.executescript(WORD_EXAMPLE_SCHEMA)
            rows = conn.execute(
                """SELECT id, language, translation, term FROM words
                   WHERE language IN ('en', 'nl') AND TRIM(COALESCE(example, '')) = '' ORDER BY id"""
            ).fetchall()
            if conn.execute("SELECT 1 FROM sqlite_schema WHERE name = 'pilot_set_card_text'").fetchone():
                rows.extend(conn.execute(
                    """SELECT DISTINCT w.id, w.language, t.prompt, t.answer
                       FROM pilot_set_card_text t JOIN words w ON w.id = t.word_id
                       WHERE w.language IN ('en', 'nl') AND (t.prompt != w.translation OR t.answer != w.term)
                         AND NOT EXISTS (
                           SELECT 1 FROM pilot_word_examples e
                           WHERE e.word_id = w.id AND e.prompt = t.prompt AND e.answer = t.answer
                         )
                       ORDER BY w.id"""
                ))
            for word_id, language, prompt, answer in rows:
                targets[language, prompt, answer].append((path, word_id))
    return targets


def fill_examples(paths, generator, limit):
    pending = pending_examples(paths)
    if not pending:
        return 0, 0
    by_language = defaultdict(list)
    for key in pending:
        by_language[key[0]].append(key)
    jobs = [
        (language, group)
        for language, keys in by_language.items()
        for group in batched(keys, BATCH_SIZE)
    ][:limit]

    def generate(job):
        language, keys = job
        try:
            values = generator.generate_word_examples(language, [(prompt, answer) for _, prompt, answer in keys])
        except GenerationError:
            print("Example request failed. The remaining cards can be retried.", flush=True)
            return ()
        return [(keys[index], example) for index, example in values.items()]

    added = 0
    with ThreadPoolExecutor(max_workers=min(3, len(jobs))) as pool:
        for examples in pool.map(generate, jobs):
            updates = defaultdict(list)
            for key, example in examples:
                _, prompt, answer = key
                for path, word_id in pending[key]:
                    updates[path].append((word_id, prompt, answer, example))
            for path, entries in updates.items():
                with closing(connect(path)) as conn, conn:
                    added += sum(fill_word_example(conn, *entry) for entry in entries)
    return added, sum(map(len, pending_examples(paths).values()))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", type=Path, required=True)
    parser.add_argument("--guest-dir", type=Path, required=True)
    parser.add_argument("--batches", type=int, default=3)
    parser.add_argument("--passes", type=int, default=1)
    args = parser.parse_args()
    if args.batches < 1 or args.passes < 1:
        parser.error("--batches and --passes must be positive")
    key = os.getenv("PILOT_OPENAI_API_KEY")
    if not key:
        parser.error("PILOT_OPENAI_API_KEY is missing")
    provider = os.getenv("PILOT_AI_PROVIDER", "openai")
    generator = DeckGenerator.from_environment(key, args.db.with_name("ai-usage.sqlite3"), provider)
    guest_paths = [file for file in sorted(args.guest_dir.glob("*.sqlite3")) if file.stem.isascii() and file.stem.isdecimal()]
    paths = [args.db.resolve(), *(file.resolve() for file in guest_paths)]
    for _ in range(args.passes):
        added, remaining = fill_examples(paths, generator, args.batches)
        print(f"Examples added: {added}. Remaining: {remaining}.", flush=True)
        if remaining == 0:
            break


if __name__ == "__main__":
    main()
