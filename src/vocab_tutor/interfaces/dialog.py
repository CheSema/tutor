"""Connect the menu and deck editor to optional AI workflows."""

import json
import re
from collections.abc import Awaitable, Callable
from contextlib import AbstractAsyncContextManager, nullcontext

from vocab_tutor.ai.generator import AI_RUN_LIMIT, BATCH_SIZE, DeckGenerator
from vocab_tutor.ai.prompts import (
    CHECK_SAVED_ENTRIES,
    EDIT_DONE,
    FILTER_SAVED_ENTRIES,
    requested_card_count,
)
from vocab_tutor.core.text import normalized
from vocab_tutor.decks.drafts import DeckDraft
from vocab_tutor.decks.editor import SavedDeckEditor
from vocab_tutor.decks.formats import GenerationError, clean, validate_deck
from vocab_tutor.interfaces import transfer
from vocab_tutor.interfaces.deck_view import draft_preview, saved_preview
from vocab_tutor.interfaces.menu import LANGUAGE_PICKER, Menu
from vocab_tutor.languages.dutch.numbers import dutch_number_deck
from vocab_tutor.languages.verbs import VerbFeedback
from vocab_tutor.locales.messages import EDIT_HELP, LANGUAGES, unit_title

DRAFT_BUTTONS = ("Save deck", "Edit draft", "Cancel", "Show draft")


def saved_entries_report(draft, matches, tr):
    existing = [draft[field][i - 1]["answer"] for field, indices in matches.items() for i in indices]
    total = sum(len(draft[field]) for field in matches)
    if not existing:
        return tr("All {count} entries are new to your other decks.", count=total)
    summary = tr("Already in your other decks: {saved} of {total}. New: {new}.",
                 saved=len(existing), total=total, new=total - len(existing))
    return summary + "\n" + ", ".join(existing) + "."


def finish_filtered_draft(drafts, draft, revised, language, instruction, removed, tr):
    if not removed and revised == draft:
        return tr("None of these entries are already in your decks."), DRAFT_BUTTONS
    remaining = len(revised["cards"]) + len(revised.get("photo_verbs", ()))
    if not remaining:
        drafts.set(language)
        reply = tr("All {count} entries are already in your decks. Send a new topic or choose Cancel.", count=removed)
        if revised.get("uncertain"):
            rows = ", ".join(str(row) for row in revised["uncertain"])
            reply += "\n" + tr("Unclear rows from the photo: {rows}.", rows=rows)
        return reply, ("Cancel", "Language")
    if revised.get("edits") == draft.get("edits"):
        history = draft.get("edits", [])
        total = len(draft["cards"]) + len(draft.get("photo_verbs", ()))
        revised["edits"] = [*history[-11:], {
            "before": f"Draft name: {draft['name']}. Entries: {total}.",
            "instruction": instruction,
            "after": f"Removed {removed} entries already in your decks. Entries after edit: {remaining}.",
        }]
    drafts.set(language, revised)
    result = (tr("Removed {count} entries already in your decks.", count=removed) if removed
              else tr("Draft updated: {old} → {new} cards.", old=len(draft["cards"]), new=len(revised["cards"])))
    return f"{result}\n\n{draft_preview(revised, language)}", DRAFT_BUTTONS


async def revise_saved_deck(editor: SavedDeckEditor, generator: DeckGenerator, draft, instruction: str):
    if "card_index" in draft:
        index = draft["card_index"]
        focused = {**draft, "cards": [draft["cards"][index - 1]], "sets": []}
        patch = await generator.plan_saved_edit(
            editor.profile.user_id, editor.language, focused,
            f"Correct only card 1. Keep its membership and preserve any wording the user did not ask to change.\n{instruction}",
        )
        replacements = patch.get("replace") if isinstance(patch, dict) else None
        if (not isinstance(replacements, list) or len(replacements) != 1
                or not isinstance(replacements[0], dict) or type(replacements[0].get("index")) is not int
                or replacements[0]["index"] != 1 or patch.get("name") is not None
                or patch.get("keep_first") not in (None, 1)
                or any(patch.get(field) for field in ("copy", "remove", "add", "add_verbs"))):
            raise GenerationError("Describe a correction to this card or send prompt | answer.")
        updated = editor.apply(draft, {"replace": [{**replacements[0], "index": index}]})
        await generator.reserve_generated_edit(editor.profile.user_id)
        return updated
    patch = await generator.plan_saved_edit(
        editor.profile.user_id, editor.language, draft, instruction,
        allow_saved_filter=True,
    )
    if patch == CHECK_SAVED_ENTRIES:
        return patch
    if patch == FILTER_SAVED_ENTRIES:
        matched = set(editor.shared_card_indices(draft))
        draft = {**draft, "cards": [card for i, card in enumerate(draft["cards"], 1) if i not in matched], "page": 0}
        patch = await generator.plan_saved_edit(
            editor.profile.user_id, editor.language, draft, instruction, filtered_count=len(matched),
        )
        if patch == EDIT_DONE:
            if not matched:
                raise GenerationError("None of these entries are already in your decks.")
            if not draft["cards"]:
                raise GenerationError("The set would be empty. Use Delete set to remove it.")
            return draft
    requests = patch.get("copy") if isinstance(patch, dict) else None
    if not isinstance(requests, list) or not all(isinstance(request, dict) for request in requests):
        raise GenerationError("The AI did not return usable changes.")
    copied = []
    source_answers, source_verbs = set(), set()
    for request in requests:
        number = request.get("set")
        collection, cards = editor.source(draft, number)
        condition = request.get("condition")
        source_answers.update(normalized(card["answer"]) for card in cards)
        source_verbs.update(card["key"].partition(":")[0] for card in cards if card["language"].endswith("-verbs"))
        source = {"number": number, "label": " · ".join(collection)}
        selected = await generator.select_source_cards(
            cards, instruction, source, clean(condition, 500) if condition is not None else None,
        )
        if not selected:
            raise GenerationError("No matching cards in {collection}. Try a more specific request.",
                                  collection=unit_title(editor.language, collection))
        copied.extend(selected)
    for field, existing in (("add", source_answers), ("add_verbs", source_verbs)):
        additions = patch.get(field, [])
        if existing and isinstance(additions, list):
            patch = {**patch, field: [
                card for card in additions if not isinstance(card, dict) or not isinstance(card.get("answer"), str)
                or normalized(card["answer"]) not in existing
            ]}
    updated = editor.apply(draft, patch, copied)
    if any(patch.get(field) for field in ("add", "add_verbs", "replace")):
        await generator.reserve_generated_edit(editor.profile.user_id)
    return updated


async def compose_photo_reply(current: Menu, caption: str, generator: DeckGenerator | None,
                              download: Callable[[], Awaitable[tuple[bytes, str]]], *,
                              typing_status: Callable[[], AbstractAsyncContextManager[object]] = nullcontext):
    profile = current.profile
    drafts = DeckDraft(profile)
    pending = drafts.load() if not profile.review.session else None
    tr = current.text
    if pending is None:
        return tr("Choose Make deck, then send a photo of a vocabulary list."), current.buttons()
    if pending["draft"] is not None:
        buttons = current.buttons() if current.saved_edit() else DRAFT_BUTTONS
        return tr("Save or cancel the current draft before sending another photo."), buttons
    buttons = ("Cancel", "Language")
    if generator is None:
        return tr("AI generation is unavailable. Choose Cancel."), buttons
    caption = caption.strip()
    if len(caption) > 240:
        return tr("Send the photo with a short caption or no caption."), buttons
    try:
        async with typing_status():
            image, mime = await download()
            draft = await generator.generate_from_photo(profile.user_id, pending["language"], image, mime, caption)
    except GenerationError as exc:
        return exc.localized(profile.study_language), buttons
    drafts.set(pending["language"], draft)
    return draft_preview(draft, profile.study_language), DRAFT_BUTTONS


async def compose_reply(
    current: Menu,
    text: str,
    generator: DeckGenerator | None,
    notify: Callable[[str], Awaitable[object]],
    *,
    typing_status: Callable[[], AbstractAsyncContextManager[object]] = nullcontext,
) -> tuple[str | VerbFeedback, tuple[str, ...]]:
    profile = current.profile
    drafts = DeckDraft(profile)
    pending = drafts.load() if not profile.review.session else None
    language = profile.study_language
    command = current.command(text)
    tr = current.text
    if transfer.active(current) and not pending and not profile.session:
        return current.reply(text), current.buttons()
    saved = current.saved_edit() if pending else None
    search = current.card_search_request(text, command, pending=pending is not None)
    if search is not None:
        reply = current.open_card_search(search, pending=pending is not None)
        buttons = current.buttons()
        if pending and saved is None:
            buttons = DRAFT_BUTTONS if pending["draft"] is not None else ("Cancel", "Language")
        return reply, buttons
    if command == "show draft" and not profile.review.session and current.selection != LANGUAGE_PICKER:
        if saved is not None:
            return saved_preview(saved, language)[0], current.buttons()
        if pending and pending["draft"] is not None:
            return draft_preview(json.loads(pending["draft"]), pending["language"], full=True), DRAFT_BUTTONS
        return tr("There is no draft to show yet."), ("Cancel", "Language") if pending else current.buttons()
    if saved is not None:
        try:
            reply = current.edit_saved(text, saved)
            if reply is None and generator is None:
                reply = (tr("Send prompt | answer. Leave one side empty to keep it.")
                         if "card_index" in saved else current.edit_help())
            if reply is None:
                if not text.strip() or len(text.strip()) > 500:
                    raise GenerationError("Enter an edit of up to 500 characters.")
                editor = SavedDeckEditor(profile)
                async with typing_status():
                    updated = await revise_saved_deck(editor, generator, saved, text.strip())
                if updated == CHECK_SAVED_ENTRIES:
                    reply = saved_entries_report(saved, {"cards": editor.shared_card_indices(saved)}, tr)
                else:
                    drafts.set(editor.language, updated)
                    reply = saved_preview(updated, language)[0]
        except GenerationError as exc:
            reply = exc.localized(language)
        return reply, current.buttons()
    if command in {"language", "/language"} or current.selection == LANGUAGE_PICKER:
        reply = current.handle(text)
        switched = drafts.load() if not profile.review.session else None
        if current.selection is None and switched and switched["draft"] is not None:
            switched_draft = json.loads(switched["draft"])
            if "saved_collection" in switched_draft:
                return saved_preview(switched_draft, switched["language"])[0], current.buttons()
            return draft_preview(switched_draft, switched["language"]), DRAFT_BUTTONS
        return reply, current.buttons()
    if pending:
        if command in {"cancel", "/cancel"}:
            drafts.clear()
            return tr("Draft cancelled."), current.buttons()
        if pending["draft"] is not None:
            if command == "save deck":
                draft = json.loads(pending["draft"])
                new, linked = drafts.save(pending["language"], draft)
                if linked:
                    reply = tr("Saved: {name} · {new} new cards, {linked} set links.",
                               name=draft["name"], new=new, linked=linked)
                else:
                    reply = tr("No new cards or set links to save.")
                return reply + "\n" + tr("Find the set in Chapters & lessons."), current.buttons()
            draft = json.loads(pending["draft"])
            if command.startswith("/") or command == "make deck":
                return draft_preview(draft, language), DRAFT_BUTTONS
            if command == "edit draft":
                return tr(EDIT_HELP), DRAFT_BUTTONS
            if generator is None:
                return tr("AI editing is unavailable. Your draft is intact."), DRAFT_BUTTONS
            instruction = text.strip()
            if not instruction or len(instruction) > 400:
                return tr("Enter an edit of up to 400 characters."), DRAFT_BUTTONS
            draft_language = pending["language"]
            removed = None
            try:
                async with typing_status():
                    revised = await generator.revise(
                        profile.user_id, draft_language, draft, instruction, allow_saved_filter=True,
                    )
                    if revised == FILTER_SAVED_ENTRIES:
                        filtered, removed = drafts.without_saved_entries(draft_language, draft)
                        revised = await generator.revise(
                            profile.user_id, draft_language, filtered, instruction, filtered_count=removed,
                        )
            except GenerationError as exc:
                return exc.localized(language), DRAFT_BUTTONS
            if revised == CHECK_SAVED_ENTRIES:
                matches = drafts.saved_entry_indices(draft_language, draft)
                return saved_entries_report(draft, matches, tr), DRAFT_BUTTONS
            if removed is not None:
                return finish_filtered_draft(drafts, draft, revised, draft_language, instruction, removed, tr)
            drafts.set(draft_language, revised)
            result = tr("Draft updated: {old} → {new} cards.", old=len(draft["cards"]), new=len(revised["cards"]))
            return f"{result}\n\n{draft_preview(revised, language)}", DRAFT_BUTTONS
        if not command or command.startswith("/") or len(text.strip()) > 240:
            return tr("Enter a short topic (up to 240 characters) or choose Cancel."), ("Cancel", "Language")
        topic = text.strip()
        verb_prefix = re.match(r"(?:verbs|глаголы)\s*:\s*", topic, flags=re.IGNORECASE)
        if verb_prefix:
            topic = topic[verb_prefix.end():]
        if not topic:
            return tr("Enter a topic after verbs:, for example verbs: travel."), ("Cancel", "Language")
        name, separator, subject = topic.partition("|")
        if separator:
            name, topic = name.strip(), subject.strip()
            if not name or len(name) > 42 or not topic:
                return tr("Use Set name | topic, or enter only the topic."), ("Cancel", "Language")
        try:
            language = pending["language"]
            local = dutch_number_deck(topic) if language == "nl" and not verb_prefix else None
            if local is not None:
                draft = validate_deck(local)
            elif generator is not None:
                count = min(requested_card_count(topic), AI_RUN_LIMIT)
                if count > BATCH_SIZE:
                    items = tr("verbs" if verb_prefix else "cards")
                    await notify(tr("Preparing up to {count} {items} in batches…", count=count, items=items))
                options = {"verbs": True} if verb_prefix else {}
                async with typing_status():
                    generated = await generator.generate(profile.user_id, language, topic, interpret_request=True, **options)
                uses_verb_forms = verb_prefix or generated.get("verb_language") == language
                draft = validate_deck(generated, language if uses_verb_forms else None)
                if "requested" in generated:
                    draft["requested"] = generated["requested"]
            else:
                return tr("AI generation is unavailable. Choose Cancel."), ("Cancel", "Language")
            if separator:
                draft["name"] = clean(name, 42)
            draft["topic"] = text.strip()
            if local:
                draft["number_drill"] = True
        except GenerationError as exc:
            return exc.localized(language), ("Cancel", "Language")
        except ValueError as exc:
            return tr(str(exc)), ("Cancel", "Language")
        drafts.set(pending["language"], draft)
        return draft_preview(draft, language), DRAFT_BUTTONS

    if command in {"make deck", "/make_deck"}:
        if profile.review.session:
            return tr("Stop the current session to make a deck."), current.buttons()
        current.select()
        drafts.set(profile.study_language)
        label, _ = LANGUAGES[profile.study_language]
        return (
            tr("Describe a topic for a {label} deck, for example Animals. ", label=label)
            + tr("To name a set or add to an existing AI set, use Set name | topic.") + "\n"
            + tr("For verb forms, try: 20 common verbs in different tenses.") + "\n"
            + tr("You can also send a photo of a vocabulary list."),
            ("Cancel", "Language"),
        )
    reply = current.reply(text)
    return reply, current.buttons()
