"""Prepare and read guest profiles and their starter decks."""

import os
import sqlite3
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory

from vocab_tutor.core.answers import SKILL
from vocab_tutor.decks.publish import CATALOG_NAME, install_starter_decks, read_catalog
from vocab_tutor.profile import Profile

STARTER_SETS = {
    "Everyday words": (
        ("het water", "the water"),
        ("de sleutel", "the key"),
        ("de deur", "the door"),
        ("het raam", "the window"),
        ("de tafel", "the table"),
        ("de stoel", "the chair"),
        ("het brood", "the bread"),
        ("de tas", "the bag"),
        ("de jas", "the coat"),
        ("het geld", "the money"),
    ),
    "Places and transport": (
        ("het station", "the train station"),
        ("de trein", "the train"),
        ("de halte", "the stop (bus or tram)"),
        ("de fiets", "the bicycle"),
        ("de straat", "the street"),
        ("de winkel", "the shop"),
        ("het park", "the park"),
        ("de school", "the school"),
        ("de bibliotheek", "the library"),
        ("het ziekenhuis", "the hospital"),
    ),
    "Everyday actions": (
        ("bellen", "to call (by phone)"),
        ("betalen", "to pay"),
        ("kopen", "to buy"),
        ("vragen", "to ask"),
        ("wachten", "to wait"),
        ("openen", "to open something"),
        ("sluiten", "to close something"),
        ("helpen", "to help"),
        ("zoeken", "to look for something"),
        ("vinden", "to find something"),
    ),
}


def guest_language(path: Path, user_id: int) -> str:
    if path.is_file():
        try:
            with closing(sqlite3.connect(f"{path.resolve().as_uri()}?mode=ro", uri=True)) as conn:
                row = conn.execute("SELECT language FROM pilot_study_language WHERE user_id = ?", (user_id,)).fetchone()
                if row is not None:
                    return row[0]
        except sqlite3.Error:
            # Older guest databases may predate the language setting.
            pass
    return "nl"


def seed_words(profile):
    with profile.conn:
        for unit, cards in STARTER_SETS.items():
            for answer, prompt in cards:
                word = profile.store.add_word(
                    profile.user_id, "nl", answer, prompt, initial_skill=SKILL, commit=False,
                )
                profile.conn.execute(
                    "INSERT INTO pilot_sources VALUES (?, ?, ?, ?)",
                    (word.id, "Starter", unit, ""),
                )


def register_guest(path: Path, user_id: int) -> None:
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    # Publish only a fully initialized SQLite file. The temporary directory is private.
    with TemporaryDirectory(prefix="new-", dir=path.parent) as directory:
        staged = Path(directory) / "pilot.sqlite3"
        profile = Profile(staged, user_id)
        try:
            seed_words(profile)
            catalog = path.parent.parent / CATALOG_NAME
            if catalog.is_file():
                install_starter_decks(profile, read_catalog(catalog))
            else:
                profile.seed_verbs()
        finally:
            profile.close()
        staged.chmod(0o600)
        os.replace(staged, path)
