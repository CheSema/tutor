"""Compact verb tables in plain text and Telegram HTML."""

from html import escape
from itertools import zip_longest
from textwrap import wrap


def verb_table(rows, limits, *, html: bool = False, gap: str = "  ", break_long_words: bool = False) -> str:
    widths = []
    for limit, column in zip(limits, zip(*rows, strict=True), strict=True):
        width = min(limit, max(map(len, column)))
        if not break_long_words:
            width = max(width, max(len(word) for cell in column for word in cell.split()))
        widths.append(width)

    lines = []
    for row in rows:
        cells = [
            wrap(value, width, break_long_words=break_long_words, break_on_hyphens=False)
            for value, width in zip(row, widths, strict=True)
        ]
        for line in zip_longest(*cells, fillvalue=""):
            lines.append(gap.join(value.ljust(width) for value, width in zip(line, widths, strict=True)).rstrip())
    table = "\n".join(lines)
    return f"<pre>{escape(table)}</pre>" if html else table
