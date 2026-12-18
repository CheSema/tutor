"""Build exact Dutch number drills without relying on generated spellings."""

import re

SMALL = (
    "nul", "één", "twee", "drie", "vier", "vijf", "zes", "zeven", "acht", "negen",
    "tien", "elf", "twaalf", "dertien", "veertien", "vijftien", "zestien",
    "zeventien", "achttien", "negentien",
)
TENS = ("", "", "twintig", "dertig", "veertig", "vijftig", "zestig", "zeventig", "tachtig", "negentig")
COMBINATIONS = (34, 47, 58, 69, 76, 83, 99, 101, 125, 246)
RANGE = r"(?<!\d)(?:from\s+|от\s+)?(-?\d+)\s*(?:to|through|tot|до|[-–—])\s*(-?\d+)(?!\d)"


def dutch_number(value: int) -> str:
    if not 0 <= value <= 9999:
        raise ValueError("Choose numbers from 0 to 9999.")
    if value < 20:
        return SMALL[value]
    if value < 100:
        ten, unit = divmod(value, 10)
        if not unit:
            return TENS[ten]
        if unit in (2, 3):
            prefix = SMALL[unit] + "ën"
        else:
            prefix = ("een" if unit == 1 else SMALL[unit]) + "en"
        return prefix + TENS[ten]
    if value < 1000:
        lead, rest = divmod(value, 100)
        prefix = (SMALL[lead] if lead > 1 else "") + "honderd"
        return prefix + (dutch_number(rest).replace("één", "een") if rest else "")
    lead, rest = divmod(value, 1000)
    prefix = (SMALL[lead] if lead > 1 else "") + "duizend"
    return prefix + (" " + dutch_number(rest).replace("één", "een") if rest else "")


def dutch_number_deck(topic: str):
    """Recognize explicit number ranges and lists in Dutch learning requests."""
    cue = topic.casefold()
    if not re.search(r"\b(?:numbers?|getallen|nummers|числа|чисел|цифры)\b", cue):
        return None
    prescribed = re.search(RANGE, cue)
    values: list[int] = []
    if prescribed:
        first, last = map(int, prescribed.groups())
        if not 0 <= first <= last <= 9999:
            raise ValueError("Enter a number range in ascending order, from 0 to 9999.")
        values.extend(range(first, last + 1))
        cue = cue[:prescribed.start()] + cue[prescribed.end():]
    values.extend(int(token) for token in re.findall(r"(?<!\d)-?\d+(?!\d)", cue))
    if not values:
        return None
    if re.search(r"combinations?|combinaties?|комбинаци|сочетани", cue):
        values.extend(COMBINATIONS)
    values = list(dict.fromkeys(values))
    name = f"Numbers {first}–{last}" if prescribed else "Dutch numbers"
    if prescribed and len(values) > last - first + 1:
        name += " and more"
    return {"name": name, "cards": [
        {"prompt": str(value), "answer": dutch_number(value)} for value in values
    ]}
