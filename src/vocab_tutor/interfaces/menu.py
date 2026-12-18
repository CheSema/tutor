"""Per-user menu, localized commands and training navigation."""

import json
import re

from vocab_tutor.core.practice import reminder
from vocab_tutor.core.text import normalized
from vocab_tutor.decks.drafts import DeckDraft
from vocab_tutor.decks.editor import SavedDeckEditor, revision
from vocab_tutor.decks.formats import GenerationError, clean
from vocab_tutor.decks.transfer import DeckFile
from vocab_tutor.interfaces import transfer
from vocab_tutor.interfaces.deck_view import saved_preview
from vocab_tutor.languages.verbs import VerbFeedback
from vocab_tutor.locales.messages import (
    LANGUAGES,
    SAVED_EDIT_HELP,
    WELCOME_INTRO,
    WELCOME_STEPS,
    button,
    command_for,
    say,
    set_title,
    unit_title,
)
from vocab_tutor.profile import Profile
from vocab_tutor.storage.learning import hints_enabled, set_hints

LANGUAGE_PICKER = [("", code) for code in LANGUAGES]
RENAME_CHOOSE = ("", "rename_choose")
RENAME_NAME = ("", "rename_name")
EDIT_CHOOSE = ("", "edit_choose")
DELETE_CHOOSE = ("", "delete_choose")
DELETE_CONFIRM = ("", "delete_confirm")
FIND_CARD = ("", "find_card")
HOME_SEARCH = ("", "home_search")
MANAGE_DECKS = [("", "manage_decks")]
DECK_BUTTONS = ("Make deck", "Find card", "Edit set", *transfer.ACTIONS, "Delete set", "Back")
CARD_SEARCH_LIMIT = 8
DECK_ACTIONS = {"edit set": EDIT_CHOOSE, "rename set": RENAME_CHOOSE, "delete set": DELETE_CHOOSE}


class SilentReply(str):
    """Send an embedded reminder without a notification."""


class Menu:
    def __init__(self, profile: Profile):
        self.profile = profile
        row = profile.conn.execute(
            "SELECT choices FROM pilot_menu_selection WHERE user_id = ?", (profile.user_id,),
        ).fetchone()
        self.selection = [tuple(choice) for choice in json.loads(row["choices"])] if row else None

    def text(self, template, **values):
        return say(self.profile.study_language, template, **values)

    def command(self, text):
        session = self.profile.review.session
        if session and not session.paused and session.correction is not None:
            if not text.lstrip().startswith("/") and session.correction.matches(text):
                return ""
        return command_for(text, self.profile.study_language, answering=bool(session and not session.paused))

    def edit_help(self):
        return "\n".join(self.text(line) for line in SAVED_EDIT_HELP)

    def select(self, choices: list[tuple[str, str]] | None = None) -> None:
        if self.selection == choices:
            return
        with self.profile.conn:
            if choices is None:
                self.profile.conn.execute(
                    "DELETE FROM pilot_menu_selection WHERE user_id = ?", (self.profile.user_id,),
                )
            else:
                self.profile.conn.execute(
                    """INSERT INTO pilot_menu_selection VALUES (?, ?)
                       ON CONFLICT (user_id) DO UPDATE SET choices = excluded.choices""",
                    (self.profile.user_id, json.dumps(choices)),
                )
        self.selection = choices

    def buttons(self) -> tuple[str, ...]:
        session = self.profile.review.session
        if session is not None:
            if session.paused:
                return ("Resume", "Progress", "Stop")
            return ("Don't know", "Pause", "Stop")
        draft = self.saved_edit()
        if draft is not None:
            if "card_index" in draft:
                return ("Save changes", "Cancel") if draft["cards"] != draft["original"] else ("Cancel",)
            _, page, pages = saved_preview(draft, self.profile.study_language)
            navigation = ("Previous page",) if page else ()
            if page < pages - 1:
                navigation += ("Next page",)
            return ("Save changes", "Cancel", "Source sets", "Show draft", *navigation)
        if self.selection == LANGUAGE_PICKER:
            return ("Nederlands", "English", "Back")
        if self.selection == MANAGE_DECKS:
            return DECK_BUTTONS
        if transfer.active(self):
            return ("Cancel",)
        if self.selection is not None:
            if self.finding_card:
                return ("Back",)
            if self.selection and self.selection[0] == DELETE_CONFIRM:
                return ("Confirm deletion", "Cancel")
            if self.selection and self.selection[0] == EDIT_CHOOSE:
                return ("Rename set", "Back")
            if self.selection and self.selection[0] in (RENAME_CHOOSE, RENAME_NAME, DELETE_CHOOSE):
                return ("Back",)
            return ("Rename set", "Edit set", "Delete set", "Back")
        return ("Review", "Verbs", "Chapters & lessons", "Mistakes", "Focus", "Progress",
                "Manage decks", "Find card", "Language")

    @property
    def finding_card(self):
        return bool(self.selection and self.selection[0] in (FIND_CARD, HOME_SEARCH))

    def card_search_request(self, text, command, *, pending=False):
        if command == "/fix":
            parts = text.strip().split(maxsplit=1)
            return parts[1] if len(parts) == 2 else ""
        if command == "find card" or text.strip().casefold() == "найти карточку":
            return ""
        if not pending and not self.profile.review.session:
            match = re.fullmatch(r"(?:fix card|исправь карточку)\s+(.+)", text.strip(), re.IGNORECASE)
            if match:
                return match[1]
        return None

    def open_card_search(self, text, *, pending):
        if self.profile.review.session:
            return self.text("Stop the current session to find and edit a card.")
        if pending:
            return self.text("Save or cancel the current draft before searching for a card.")
        return self.search_cards(text)

    def search_cards(self, text):
        origin = self.selection[0] if self.finding_card else (
            HOME_SEARCH if self.selection is None else FIND_CARD
        )
        query = normalized(text.strip().strip("«»\"“”"))
        prompt = self.text("Send a word, translation or part of the card.")
        if not query:
            self.select([origin])
            return prompt
        if len(query) > 160:
            self.select([origin])
            return self.text("Search for up to 160 characters.")
        editor = SavedDeckEditor(self.profile)
        matches = editor.find_cards(query, CARD_SEARCH_LIMIT + 1)
        if not matches:
            self.select([origin])
            return self.text("No cards found in this language. Try another word or translation.")
        visible = matches[:CARD_SEARCH_LIMIT]
        self.select([origin, *visible])
        lines = [self.text("Send the card number to edit it, or send a new search.")]
        if len(matches) > CARD_SEARCH_LIMIT:
            lines.append(self.text("Showing the first {count} matches. Narrow the search to see others.",
                                   count=CARD_SEARCH_LIMIT))
        for i, (source, unit, _, hint, answer) in enumerate(visible, 1):
            title = set_title(editor.language, (source, unit))
            line = f"{i}. {' '.join(hint.split())[:115]} → {' '.join(answer.split())[:80]}"
            lines.append(f"{line}\n    {' '.join(title.split())[:105]}")
        return "\n".join(lines)

    def choose_card(self, text, command):
        if command in {"back", "/back", "cancel", "/cancel"}:
            if self.selection[0] == HOME_SEARCH:
                self.select()
                return self.text("Choose Review or a set.")
            self.select(MANAGE_DECKS)
            return self.text("Choose what to do with your decks.")
        if command.startswith("/"):
            return self.text("Send the card number to edit it, or send a new search.")
        number = text.strip()
        if not re.fullmatch(r"[1-9]", number) or int(number) >= len(self.selection):
            return self.search_cards(text)
        source, unit, word_id, prompt, answer = self.selection[int(number)]
        editor = SavedDeckEditor(self.profile)
        collection = (source, unit)
        try:
            draft = editor.open(collection, [])
        except GenerationError:
            draft = None
        if draft is not None:
            for index, card in enumerate(draft["cards"], 1):
                if (card["id"], card["prompt"], card["answer"]) == (word_id, prompt, answer):
                    draft["card_index"] = index
                    DeckDraft(self.profile).set(editor.language, draft)
                    self.select()
                    return saved_preview(draft, editor.language)[0]
        self.select(self.selection[:1])
        return self.text("This card changed since the search. Send the word again.")

    def saved_edit(self):
        pending = DeckDraft(self.profile).load()
        if pending and pending["draft"]:
            draft = json.loads(pending["draft"])
            if "saved_collection" in draft:
                return draft
        return None

    def show_sets(self, action=None):
        progress = self.profile.decks.collection_progress()
        choices = [(source, unit) for source, unit, _, _ in progress]
        if action and not choices:
            return self.text("No decks in this language yet.")
        self.select([action, *choices] if action else choices)
        language = self.profile.study_language
        if action == RENAME_CHOOSE:
            prompt = self.text("Send the set number and new name, for example: 1 My words.")
        elif action:
            prompt = self.text("Send the set number.")
        else:
            prompt = (self.text("Send a number to practice, or choose Edit set, Delete set or Rename set.") + "\n"
                      + self.text("Counts show cards confirmed on spaced reviews."))
        return (
            prompt + "\n"
            + "\n".join(
                f"{i}. {set_title(language, (source, unit))} · {correct}/{total}"
                for i, (source, unit, correct, total) in enumerate(progress, 1)
            )
        )

    def edit_saved(self, text, draft):
        command = self.command(text)
        drafts = DeckDraft(self.profile)
        editor = SavedDeckEditor(self.profile)
        language = editor.language
        if command in {"cancel", "back", "/cancel"}:
            drafts.clear()
            if "card_index" in draft:
                return self.text("Changes discarded.")
            return self.text("Changes discarded.") + "\n\n" + self.show_sets()
        if command == "save changes":
            if draft["cards"] == draft["original"] and draft["name"] == draft["saved_collection"][1]:
                return self.text("No changes to save.") + "\n\n" + saved_preview(draft, language)[0]
            added, removed = editor.save(draft, drafts)
            name = unit_title(language, (draft["saved_collection"][0], draft["name"]))
            if "card_index" in draft:
                return self.text("Card corrected in {name}.", name=name)
            return self.text("Saved: {name} · {added} added, {removed} removed.",
                             name=name, added=added, removed=removed)
        if "card_index" in draft:
            if command.startswith("/"):
                return saved_preview(draft, language)[0]
            if "|" not in text:
                return None
            index = draft["card_index"]
            card = draft["cards"][index - 1]
            prompt, _, answer = text.partition("|")
            updated = editor.apply(draft, {"replace": [{
                "index": index, "prompt": prompt.strip() or card["prompt"], "answer": answer.strip() or card["answer"],
            }]})
            drafts.set(language, updated)
            return saved_preview(updated, language)[0]
        if command == "source sets":
            sets = "\n".join(f"{i}. {set_title(language, pair)}" for i, pair in enumerate(draft["sets"], 1))
            return self.text("Source sets in this language") + f"\n{sets}\n\n" + self.edit_help()
        if command in {"previous page", "next page"}:
            draft["page"] += 1 if command == "next page" else -1
            rendered, draft["page"], _ = saved_preview(draft, language)
            drafts.set(editor.language, draft)
            return rendered
        if command.startswith("/"):
            return saved_preview(draft, language)[0]
        revised = editor.manual(draft, text)
        if revised is not None:
            drafts.set(editor.language, revised)
            return saved_preview(revised, language)[0]
        return None

    def manage_sets(self, text, command):
        choices = self.selection
        assert choices is not None
        editor = SavedDeckEditor(self.profile)
        mode = choices[0] if choices else None
        if mode == DELETE_CONFIRM:
            if command in {"cancel", "/cancel", "back"}:
                return self.show_sets()
            if command != "confirm deletion":
                return self.text("Choose Confirm deletion or Cancel.")
            collection, (_, snapshot) = choices[1:]
            removed = editor.delete(collection, snapshot)
            self.select()
            return self.text("Deleted set: {name} · {count} cards removed from this set. Review history kept.",
                             name=unit_title(editor.language, collection), count=removed)
        if mode == EDIT_CHOOSE and command == "rename set":
            self.select([RENAME_CHOOSE, *choices[1:]])
            return self.text("Send the set number and new name, for example: 1 My words.")
        if mode in (EDIT_CHOOSE, DELETE_CHOOSE):
            raw_number = text.strip()
            if not re.fullmatch(r"[0-9]{1,6}", raw_number) or not 1 <= int(raw_number) < len(choices):
                return self.text("Send a set number from the list.")
            collection = choices[int(raw_number)]
            if mode == EDIT_CHOOSE:
                draft = editor.open(collection, choices[1:])
                DeckDraft(self.profile).set(editor.language, draft)
                self.select()
                return saved_preview(draft, editor.language)[0]
            cards = editor.cards(collection)
            if not cards:
                return self.show_sets()
            self.select([DELETE_CONFIRM, collection, ("", revision(cards))])
            label = set_title(editor.language, collection)
            return (
                self.text("Delete {set_name} ({count} cards)?", set_name=label, count=len(cards)) + "\n"
                + self.text("Cards in other sets and review history will be kept.")
            )
        if mode not in (RENAME_CHOOSE, RENAME_NAME) and command in {"edit set", "delete set"}:
            select_mode = EDIT_CHOOSE if command == "edit set" else DELETE_CHOOSE
            self.select([select_mode, *choices])
            return self.text("Send the set number.")
        return None

    def rename_set(self, collection: tuple[str, str], text: str) -> str:
        try:
            name = clean(text, 42)
            self.profile.decks.rename_collection(collection, name)
        except GenerationError as exc:
            return exc.localized(self.profile.study_language)
        except ValueError as exc:
            return self.text(str(exc))
        self.select()
        old = unit_title(self.profile.study_language, collection)
        return self.text("Renamed: {old} → {new}.", old=old, new=name)

    def handle(self, text: str) -> str:
        reply = self.reply(text)
        if isinstance(reply, DeckFile):
            return reply.data.decode()
        return reply.plain_text() if isinstance(reply, VerbFeedback) else reply

    def reply(self, text: str) -> str | VerbFeedback | DeckFile:
        command = self.command(text)
        if not self.profile.session and (transfer.active(self) or
                command.lstrip("/").title() in transfer.ACTIONS) and not DeckDraft(self.profile).load():
            try:
                return transfer.reply(self, text, command)
            except GenerationError as exc:
                return exc.localized(self.profile.study_language)
        request = self.card_search_request(text, command)
        if request is not None:
            return self.open_card_search(request, pending=DeckDraft(self.profile).load() is not None)
        if self.profile.review.session is None:
            draft = self.saved_edit()
            if draft is not None:
                try:
                    return self.edit_saved(text, draft) or (
                        saved_preview(draft, self.profile.study_language)[0]
                        if "card_index" in draft else self.edit_help()
                    )
                except GenerationError as exc:
                    return exc.localized(self.profile.study_language)
        if command in {"/start", "/help", "/commands"}:
            if self.profile.review.session and not self.profile.review.session.paused:
                return self.profile.review.question()
            if self.profile.review.session is None and self.selection is None:
                welcome = f"{self.text(WELCOME_INTRO)}\n\n{self.text(WELCOME_STEPS)}"
                hint = reminder(self.profile)
                return SilentReply(welcome + hint) if hint else welcome
            language = self.profile.study_language
            return self.text(LANGUAGES[language][1]) + " · " + " | ".join(
                button(language, name) for name in self.buttons()
            )
        if command in {"mistakes", "/mistakes", "focus", "/focus"} and (
                not self.profile.session or command.startswith("/")):
            self.select()
            return self.profile.review.start_extra(command.lstrip("/"))
        if command == "/hints" and not self.profile.session:
            enabled = not hints_enabled(self.profile)
            set_hints(self.profile, enabled)
            return self.text("Hints on · only inside the welcome message, at most once a day." if enabled
                             else "Hints off. Use /hints to turn them back on.")
        if command in {"review", "/review", "resume", "/resume"}:
            self.select()
            return self.profile.review.start()
        if command in {"verbs", "/verbs"}:
            if self.profile.review.session and not self.profile.review.session.verbs:
                return self.text("Stop the current session to start Verbs.")
            self.select()
            return self.profile.review.start(verbs=True)
        if command in {"progress", "/progress"}:
            return self.profile.review.progress()
        if command in {"stop", "/stop"}:
            self.select()
            return self.profile.review.stop()
        if command in {"pause", "/pause"}:
            return self.profile.review.pause()
        if command in {"language", "/language"}:
            if self.profile.review.session:
                return self.text("Stop the current session to change language.")
            self.select(LANGUAGE_PICKER)
            language = self.profile.study_language
            return self.text("Choose a study language. Current: {label}.", label=button(language, LANGUAGES[language][0]))
        if self.selection == LANGUAGE_PICKER:
            for code, (label, direction) in LANGUAGES.items():
                if command == label.casefold():
                    self.profile.decks.choose_language(code)
                    self.select()
                    return f"{button(code, label)} · {self.text(direction)}\n" + self.text("Choose Review or a set.")
            if command in {"back", "/back"}:
                self.select()
                return self.text("Choose Review or a set.")
            return self.text("Choose Nederlands, English, or Back.")
        if command in {"chapters & lessons", "/chapters"}:
            if self.profile.review.session:
                return self.text("Stop the current session to choose a different chapter.")
            return self.show_sets()
        if command in {"manage decks", "/decks"} and not self.profile.review.session:
            self.select(MANAGE_DECKS)
            return self.text("Choose what to do with your decks.")
        if self.selection == MANAGE_DECKS:
            if command in {"back", "/back"}:
                self.select()
                return self.text("Choose Review or a set.")
            if command in DECK_ACTIONS:
                return self.show_sets(DECK_ACTIONS[command])
            return self.text("Choose what to do with your decks.")
        if self.finding_card:
            return self.choose_card(text, command)
        if self.selection is not None:
            if command in {"back", "/back"}:
                if self.selection and self.selection[0] in (EDIT_CHOOSE, DELETE_CHOOSE, DELETE_CONFIRM):
                    return self.show_sets()
                self.select()
                return self.text("Choose Review or a chapter.")
            try:
                managed = self.manage_sets(text, command)
            except GenerationError as exc:
                return exc.localized(self.profile.study_language)
            if managed is not None:
                return managed
            choices = self.selection
            if choices and choices[0] == RENAME_NAME:
                return self.rename_set(choices[1], text)
            rename = bool(choices and choices[0] == RENAME_CHOOSE)
            if command == "rename set" and not rename:
                self.select([RENAME_CHOOSE, *choices])
                return self.text("Send the set number and new name, for example: 1 My words.")
            if rename:
                collections = choices[1:]
                shortcut = re.fullmatch(r"([0-9]{1,6})[^\S\n]+(.+)", text.strip())
                if shortcut is None:
                    return self.text("Send the set number and new name, for example: 1 My words.")
                number = int(shortcut[1])
                if 1 <= number <= len(collections):
                    return self.rename_set(collections[number - 1], shortcut[2])
                return self.text("Choose a set number from the list.")
            if command in {str(i) for i in range(1, len(choices) + 1)}:
                collection = choices[int(command) - 1]
                self.select()
                return self.profile.review.start(collection)
            return self.text("Send a set number to practice or choose Rename set.")
        if command in {"don't know", "don’t know", "show answer", "/show"}:
            return self.profile.review.review_answer(None)
        return self.profile.review.review_answer(text)
