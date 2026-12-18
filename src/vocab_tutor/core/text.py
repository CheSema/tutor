"""Canonical spelling shared by grading, search and imports."""

import unicodedata


def normalized(text: str) -> str:
    text = unicodedata.normalize("NFC", text).casefold().strip().rstrip(".!?").strip()
    return " ".join(text.split())
