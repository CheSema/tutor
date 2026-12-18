"""Explicit deck transfer steps. Uploaded data never runs through the command parser."""

import json
from collections import defaultdict

from vocab_tutor.decks.editor import SavedDeckEditor, indices
from vocab_tutor.decks.formats import GenerationError
from vocab_tutor.decks.transfer import export, identity, parse
from vocab_tutor.locales.messages import set_title

ACTIONS = ("Import", "Export", "Merge", "Duplicates")
IMPORT = ("", "transfer-import")
SAVE = ("", "transfer-save")
EXPORT = ("", "transfer-export")
MERGE = ("", "transfer-merge")


def active(menu):
    return bool(menu.selection and menu.selection[0] in (IMPORT, SAVE, EXPORT, MERGE))


def preview(menu, cards):
    unique = {}
    seen = set()
    for card in cards:
        key = card["language"], card["id"] or identity(card)
        if key not in seen and identity(card) not in unique:
            unique[identity(card)] = card
            seen.add(key)
    if not unique:
        raise GenerationError("No cards found.")
    menu.select([SAVE, ("", json.dumps(list(unique.values()), ensure_ascii=False))])
    sample = [f"• {c['prompt']} → {c['answer']}" for c in list(unique.values())[:3]]
    return "\n".join([menu.text("New set · {n} cards", n=len(unique)), *sample,
                      menu.text("Duplicates skipped · {n}. First occurrence wins.", n=len(cards)-len(unique)),
                      menu.text("Send a new name to save a copy, or Cancel.")])


def upload(menu, data):
    try:
        return preview(menu, parse(data, menu.profile.study_language))
    except GenerationError as exc:
        return exc.localized(menu.profile.study_language)


def duplicates(menu, editor, sets):
    groups = defaultdict(list)
    for collection in sets:
        for card in editor.cards(collection):
            groups[identity(card)].append(set_title(editor.language, collection))
    shared = [(key, names) for (_, key), names in groups.items() if len(names) > 1]
    return "\n".join([menu.text("Repeated cards · {n}", n=len(shared)),
                      *(f"• {key} — {', '.join(names[:3])}" for key, names in shared[:10])])


def reply(menu, text, command):
    editor = SavedDeckEditor(menu.profile)
    if active(menu):
        step = menu.selection[0]
        if command in ("back", "/back", "cancel", "/cancel", "/start"):
            menu.select()
            return menu.text("Choose Review or a set.")
        if step == IMPORT:
            return upload(menu, text.encode())
        if step == SAVE:
            if text.strip().startswith("/"):
                return menu.text("Send a new name to save a copy, or Cancel.")
            cards = json.loads(menu.selection[1][1])
            collection = editor.create(text, cards)
            menu.select()
            return menu.text("Saved {name} · {n} cards.", name=collection[1], n=len(cards))
        sets = menu.selection[1:]
        numbers = indices(text, len(sets))
        if step == EXPORT:
            if len(numbers) != 1:
                return menu.text("Choose one set number.")
            result = export(menu.profile, sets[numbers[0]-1])
            menu.select()
            return result
        if len(numbers) < 2:
            return menu.text("Choose two or more set numbers, e.g. 1 3.")
        return preview(menu, [c for i in numbers for c in editor.cards(sets[i-1])])

    action = command.lstrip("/")
    if action == "import":
        menu.select([IMPORT])
        return menu.text("Send a Tutor JSON or TSV file, or paste one prompt | answer per line.")
    sets = menu.profile.collections()
    if action == "duplicates":
        return duplicates(menu, editor, sets)
    if not sets:
        return menu.text("No cards found.")
    if action == "merge" and len(sets) < 2:
        return menu.text("You need at least two sets to merge.")
    menu.select([EXPORT if action == "export" else MERGE, *sets])
    title = menu.text("Choose one set number." if action == "export"
                      else "Choose two or more set numbers, e.g. 1 3.")
    return "\n".join([title, *(f"{i}. {set_title(editor.language, c)}" for i, c in enumerate(sets, 1))])
