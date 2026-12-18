"""Render generated drafts and saved-deck previews for Tutor UI."""

from vocab_tutor.languages.english.verbs import display_prompt
from vocab_tutor.languages.verbs import verb_from_entry
from vocab_tutor.locales.messages import say, set_title, unit_title


def photo_preview(draft, language):
    cards, verbs = draft["cards"], draft["photo_verbs"]
    lines = [say(language, "Photo draft: {name} · {words} vocabulary cards · {verbs} verbs",
                 name=draft["name"], words=len(cards), verbs=len(verbs))]
    if cards:
        lines.extend(("", say(language, "Vocabulary cards")))
        for card in cards:
            lines.append(f"{card['prompt']} → {card['answer']}")
            if card.get("example"):
                lines.append(f"  {card['example']}")
    if verbs:
        lines.extend(("", say(language, "Verb forms")))
        for entry in verbs:
            verb = verb_from_entry(language, entry)
            if language == "en":
                forms = (verb.lemma, verb.past, verb.participle, verb.present, verb.ing)
            else:
                forms = (verb.lemma, verb.present[1], verb.past[1], verb.perfect[1])
            lines.append(f"{entry['prompt']} → {' · '.join(forms)}")
            for example in entry["examples"]:
                _, answer = verb.exercise(example["form"])
                lines.append(f"  {example['sentence'].replace('___', answer)}")
    if draft["uncertain"]:
        lines.extend(("", say(language, "Unclear entries to check")))
        lines.extend(f"• {say(language, 'Row {number}', number=row)}" for row in draft["uncertain"])
    lines.extend(("", say(language, "Check the draft, then choose Save deck.")))
    return "\n".join(lines)


def draft_preview(draft, language="nl", *, full=False) -> str:
    if "photo_verbs" in draft:
        return photo_preview(draft, language)
    cards = draft["cards"]
    verb_language = draft.get("verb_language")
    items = say(language, "verbs" if verb_language else "cards")
    lines = [say(language, "Draft: {name} · {count} {items}", name=draft["name"], count=len(cards), items=items)]
    if verb_language == "nl":
        lines.append(say(language, "Forms shown: Present (hij/zij) · Simple past · Perfect"))
    length = sum(map(len, lines))
    for index, card in enumerate(cards):
        line = f"{card['prompt']} → {card['answer']}"
        if verb_language == "nl":
            line += f" · {card['present_hij']} / {card['past']} / {card['auxiliary']} + {card['participle']}"
        elif verb_language == "en":
            line += f" · {card['present']} / {card['past']} / {card['participle']} / {card['ing']}"
        elif card.get("example"):
            line += f"\n  {card['example']}"
        if not full and length + len(line) > 3500:
            lines.append(say(language, "…and {count} more {items}.", count=len(cards) - index, items=items))
            break
        lines.append(line)
        length += len(line) + 1
    requested = draft.get("requested", len(cards))
    if requested > len(cards):
        lines.append(say(language, "Prepared {count} of {requested}. You can add another batch to this set.",
                         count=len(cards), requested=requested))
    lines.append(say(language, "Choose Save deck to add it to your sets."))
    return "\n".join(lines)


def saved_preview(draft, language="nl"):
    cards = draft["cards"]
    if "card_index" in draft:
        index = draft["card_index"] - 1
        card = cards[index]
        title = set_title(language, draft["saved_collection"])
        prompt = card["prompt"]
        if card["language"] == "en-verbs":
            prompt = display_prompt(prompt)
        line = f"{prompt} → {card['answer']}"
        if card == draft["original"][index]:
            help_text = say(language, "Describe the correction or send prompt | answer. Leave one side empty to keep it.")
        else:
            help_text = say(language, "Choose Save changes to apply this correction.")
        return f"{title}\n\n{line}\n\n{help_text}", 0, 1
    original = {card["id"]: card for card in draft["original"]}
    kept = {card["id"] for card in cards}
    added = sum(card["id"] not in original for card in cards)
    removed = len(original.keys() - kept)
    changed = sum(card["id"] in original and card != original[card["id"]] for card in cards)
    def wording(card):
        prompt = card["prompt"]
        if language == "en" and card["language"] == "en-verbs":
            prompt = display_prompt(prompt)
        answers = " / ".join((card["answer"], *card.get("variants", ())))
        return f"{prompt} → {answers}".replace("\n", " ")

    pages = [""]
    for index, card in enumerate(cards, 1):
        marker = "+ " if card["id"] not in original else "~ " if card != original[card["id"]] else ""
        line = f"{marker}{index}. {wording(card)}\n"
        if len(pages[-1]) + len(line) > 2200:
            pages.append("")
        pages[-1] += line
    page = max(0, min(draft.get("page", 0), len(pages) - 1))
    name = unit_title(language, (draft["saved_collection"][0], draft["name"]))
    header = say(language, "Edit set · {name} · {count} cards", name=name, count=len(cards))
    if added or removed or changed or draft["name"] != draft["saved_collection"][1]:
        header += "\n" + say(language, "Staged: +{added}, −{removed}, {changed} edited. Choose Save changes to apply.",
                             added=added, removed=removed, changed=changed)
        delta = [card for card in cards if card["id"] not in original or card != original[card["id"]]]
        if delta:
            examples = [wording(card)[:150] for card in delta[:5]]
            header += "\n" + "\n".join(examples)
        if removed:
            discarded = [card for word_id, card in original.items() if word_id not in kept]
            examples = [wording(card)[:120] for card in discarded[:3]]
            header += "\n" + say(language, "Removed: ") + " · ".join(examples)
    else:
        header += "\n" + say(language, "Send an edit or choose Source sets to copy cards.")
        header += "\n" + say(language, "Use variants CARD answer | answer, or variants CARD to clear.")
    heading = say(language, "Page {page}/{pages}", page=page + 1, pages=len(pages))
    return f"{header}\n\n{heading}\n{pages[page].rstrip()}", page, len(pages)
