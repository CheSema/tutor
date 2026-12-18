"""Stage edits to a saved set; save only memberships and set-specific text."""

import hashlib
import json
import re
from collections import Counter

from vocab_tutor.core.answers import SKILL
from vocab_tutor.core.text import normalized
from vocab_tutor.decks.examples import fill_word_example, validate_word_example
from vocab_tutor.decks.formats import GenerationError, clean, validate_deck
from vocab_tutor.languages.verbs import exercise_cards, verb_from_entry, verb_language
from vocab_tutor.storage.cards import save_card_override


def indices(text, total):
    numbers = set()
    for token in re.split(r"\s*,\s*|\s+", text.strip()):
        bounds = re.fullmatch(r"(\d{1,8})(?:-(\d{1,8}))?", token)
        if not bounds:
            raise GenerationError("Use card numbers or ranges, for example 2,4-6.")
        first, last = int(bounds[1]), int(bounds[2] or bounds[1])
        if first < 1 or last < first or last > total:
            raise GenerationError("Choose card numbers from the list.")
        numbers.update(range(first, last + 1))
    return sorted(numbers)


def position(number, total):
    if type(number) is not int or not 1 <= number <= total:
        raise GenerationError("Choose a number from the list.")
    return number - 1


def revision(cards):
    payload = json.dumps(cards, ensure_ascii=False, sort_keys=True).encode()
    return hashlib.sha256(payload).hexdigest()


class SavedDeckEditor:
    def __init__(self, profile):
        self.profile = profile
        self.conn = profile.conn
        self.language = profile.study_language

    def cards(self, collection):
        rows = self.conn.execute(
            """SELECT DISTINCT id, language, key, prompt, answer, variants FROM pilot_deck_cards
               WHERE user_id = ? AND language IN (?, ?) AND source = ? AND unit = ? ORDER BY id""",
            (self.profile.user_id, self.language, verb_language(self.language), *collection),
        )
        cards = []
        for row in rows:
            card = dict(row)
            variants = card.pop("variants")
            if variants:
                card["variants"] = json.loads(variants)
            cards.append(card)
        return cards

    def find_cards(self, query, limit):
        rows = self.conn.execute(
            """SELECT DISTINCT source, unit, id, key, language, prompt, answer, variants
               FROM pilot_deck_cards WHERE user_id = ? AND language IN (?, ?)""",
            (self.profile.user_id, self.language, verb_language(self.language)),
        )
        whole = re.compile(r"(?<!\w)" + re.escape(query) + r"(?!\w)")
        matches = []
        for row in rows:
            fields = [row["prompt"], row["answer"], *json.loads(row["variants"] or "[]")]
            if row["language"].endswith("-verbs"):
                fields.append(row["key"].partition(":")[0])
            fields = [normalized(field) for field in fields]
            if query not in fields and not any(query in field for field in fields):
                continue
            rank = 0 if query in fields else 1 if any(whole.search(field) for field in fields) else 2
            matches.append((rank, row["source"], row["unit"], row["id"], row["prompt"], row["answer"]))
        return [match[1:] for match in sorted(matches)[:limit]]

    def shared_card_indices(self, draft):
        rows = self.conn.execute(
            """SELECT DISTINCT w.id, w.language, w.term FROM words w
               JOIN pilot_sources p ON p.word_id = w.id
               WHERE w.user_id = ? AND w.language IN (?, ?) AND (p.source, p.unit) != (?, ?)""",
            (self.profile.user_id, self.language, verb_language(self.language), *draft["saved_collection"]),
        ).fetchall()
        ids = {row["id"] for row in rows}
        keys = {(row["language"], normalized(row["term"])) for row in rows}
        return [
            i for i, card in enumerate(draft["cards"], 1)
            if card["id"] in ids or (card["id"] is None and (card["language"], normalized(card["key"])) in keys)
        ]

    def open(self, collection, sets):
        cards = self.cards(collection)
        if not cards:
            raise GenerationError("That set no longer exists. Open Chapters & lessons again.")
        return {
            "saved_collection": list(collection), "name": collection[1], "snapshot": revision(cards),
            "sets": sets, "original": cards, "cards": cards, "page": 0,
        }

    def source(self, draft, number):
        collection = draft["sets"][position(number, len(draft["sets"]))]
        if list(collection) == draft["saved_collection"]:
            raise GenerationError("That is the set you are editing. Choose another source set.")
        cards = self.cards(collection)
        if not cards:
            raise GenerationError("The source set is empty or no longer exists.")
        return collection, cards

    def _new_cards(self, draft, words, verbs):
        cards = []
        for entry in words:
            answer = clean(entry.get("answer"), 500)
            prompt = clean(entry.get("prompt"), 500)
            if not normalized(answer) or not normalized(prompt):
                raise GenerationError("Enter both a prompt and an answer.")
            card = {"id": None, "language": self.language, "key": normalized(answer), "prompt": prompt, "answer": answer}
            example = validate_word_example(entry.get("example"), answer)
            if example:
                card["example"] = example
            cards.append(card)
        if verbs:
            language = self.language
            entries = validate_deck({"name": draft["name"][:42], "cards": verbs}, language)["cards"]
            for entry in entries:
                verb = verb_from_entry(language, entry)
                cards.extend(
                    {"id": None, "language": verb_language(language), "key": key, "prompt": prompt,
                     "answer": answer, "verb": entry}
                    for key, _, prompt, answer in exercise_cards(language, (verb,))
                )
        return cards

    def apply(self, draft, patch, copied=()):
        if not isinstance(patch, dict):
            raise GenerationError("The AI did not return usable changes.")
        original = draft["cards"]
        size = len(original)
        keep = patch.get("keep_first")
        if keep is None:
            keep = size
        if type(keep) is not int or not 0 <= keep <= size:
            raise GenerationError("The edit referred to a card outside the list.")
        remove, replace, add, add_verbs = (patch.get(key, []) for key in ("remove", "replace", "add", "add_verbs"))
        if not all(isinstance(part, list) for part in (remove, replace, add, add_verbs)) or not all(
            isinstance(card, dict) for card in replace + add + add_verbs
        ):
            raise GenerationError("The AI did not return usable changes.")
        removed = {position(number, size) for number in remove}
        replacements = {}
        for change in replace:
            index = position(change.get("index"), size)
            if index >= keep or index in removed or index in replacements:
                raise GenerationError("The edit gave conflicting changes to a card.")
            prompt = "\n".join(clean(line, 500) for line in (change.get("prompt") or "").splitlines() if line.strip())
            answer = clean(change.get("answer"), 500)
            if not normalized(prompt) or not normalized(answer) or len(prompt) > 500:
                raise GenerationError("Enter a prompt and an answer of up to 500 characters each.")
            card = {**original[index], "prompt": prompt, "answer": answer}
            if card["language"] == self.language:
                if (prompt, answer) != (original[index]["prompt"], original[index]["answer"]):
                    card.pop("example", None)
                example = validate_word_example(change.get("example"), answer)
                if example:
                    card["example"] = example
            if card["id"] is None and "verb" not in card:
                card["key"] = normalized(answer)
            replacements[index] = card
        name = draft["name"] if patch.get("name") is None else clean(patch["name"], 42)
        kept = [replacements.get(i, card) for i, card in enumerate(original[:keep]) if i not in removed]
        def identity(card):
            language = card["language"]
            return language, card["key"] if language.endswith("-verbs") else normalized(card["answer"])

        existing_ids = {card["id"] for card in kept if card["id"] is not None}
        counts = Counter(identity(card) for card in kept)
        previous = Counter(identity(card) for card in original)
        if any(count > max(1, previous[key]) for key, count in counts.items()):
            raise GenerationError("The edit would make two cards have the same answer.")
        existing_keys = set(counts)
        for card in [*copied, *self._new_cards(draft, add, add_verbs)]:
            key = identity(card)
            if key not in existing_keys and card["id"] not in existing_ids:
                kept.append(card)
                existing_keys.add(key)
                if card["id"] is not None:
                    existing_ids.add(card["id"])
        if not kept:
            raise GenerationError("The set would be empty. Use Delete set to remove it.")
        if kept == original and name == draft["name"]:
            raise GenerationError("No changes to preview. Check whether these cards are already in the set.")
        return {**draft, "cards": kept, "name": name, "page": 0}

    def manual(self, draft, text):
        command, _, rest = text.strip().partition(" ")
        command = command.casefold()
        if command in {"variants", "варианты"}:
            number, _, values = rest.strip().partition(" ")
            if not number.isascii() or not number.isdecimal() or len(number) > 8:
                raise GenerationError("Use variants CARD answer | answer, or variants CARD to clear.")
            cards = list(draft["cards"])
            index = position(int(number), len(cards))
            card = dict(cards[index])
            parts = values.split("|") if values else []
            if len(parts) > 5:
                raise GenerationError("Enter up to five alternative answers.")
            seen = {normalized(card["answer"])}
            variants = []
            for part in parts:
                answer = clean(part, 100)
                key = normalized(answer)
                if key and key not in seen:
                    variants.append(answer)
                    seen.add(key)
            if variants:
                card["variants"] = variants
            else:
                card.pop("variants", None)
            cards[index] = card
            return {**draft, "cards": cards, "page": draft.get("page", 0)}
        if command in {"copy", "копировать"}:
            number, _, selection = rest.strip().partition(" ")
            if not number.isascii() or not number.isdecimal() or len(number) > 8:
                raise GenerationError("Use copy SET [CARDS], for example copy 3 2,4-6.")
            _, cards = self.source(draft, int(number))
            chosen = [cards[i - 1] for i in indices(selection, len(cards))] if selection else cards
            return self.apply(draft, {}, chosen)
        if command in {"remove", "убрать"} and re.fullmatch(r"[\d,\s-]+", rest):
            return self.apply(draft, {"remove": indices(rest, len(draft["cards"]))})
        if command not in {"add", "edit", "добавить", "исправить"} or "|" not in rest:
            return None
        editing = command in {"edit", "исправить"}
        number, _, rest = rest.strip().partition(" ") if editing else ("", "", rest)
        prompt, _, answer = rest.partition("|")
        if editing:
            if not number.isascii() or not number.isdecimal() or len(number) > 8:
                raise GenerationError("Use edit CARD prompt | answer.")
            return self.apply(draft, {"replace": [{"index": int(number), "prompt": prompt, "answer": answer}]})
        return self.apply(draft, {"add": [{"prompt": prompt, "answer": answer}]})

    def _check_snapshot(self, collection, snapshot):
        cards = self.cards(collection)
        if not cards or revision(cards) != snapshot:
            raise GenerationError("This set changed since you opened it. Cancel and reopen it to continue.")
        return cards

    def _detach(self, collection, word_ids):
        self.conn.executemany(
            "DELETE FROM pilot_sources WHERE source = ? AND unit = ? AND word_id = ?",
            [(*collection, word_id) for word_id in word_ids],
        )

    def delete(self, collection, snapshot):
        with self.conn:
            self.conn.execute("BEGIN IMMEDIATE")
            cards = self._check_snapshot(collection, snapshot)
            self._detach(collection, (card["id"] for card in cards))
        return len(cards)

    def _attach(self, collection, word_id):
        if not self.conn.execute(
            "SELECT 1 FROM pilot_sources WHERE word_id = ? AND source = ? AND unit = ?",
            (word_id, *collection),
        ).fetchone():
            self.conn.execute("INSERT INTO pilot_sources VALUES (?, ?, ?, '')", (word_id, *collection))

    def save(self, draft, drafts):
        collection = tuple(draft["saved_collection"])
        destination = collection[0], draft["name"]
        with self.conn:
            self.conn.execute("BEGIN IMMEDIATE")
            before = self._check_snapshot(collection, draft["snapshot"])
            if destination != collection and destination in self.profile.decks.collections(self.language):
                raise GenerationError("A set with that name already exists.")
            staged_verbs = {
                card["verb"]["answer"]: card["verb"] for card in draft["cards"] if "verb" in card
            }
            if staged_verbs:
                self.profile.decks.save_verb_set(
                    self.language, collection[1], list(staged_verbs.values()), source=collection[0],
                )
            kept = self._write_cards(collection, draft['cards'])
            self._detach(collection, {card["id"] for card in self.cards(collection)} - kept)
            if destination != collection:
                self.conn.executemany(
                    "UPDATE pilot_sources SET unit = ? WHERE source = ? AND unit = ? AND word_id = ?",
                    [(destination[1], *collection, word_id) for word_id in kept],
                )
            drafts.delete_in_transaction(self.language)
        old_ids = {card["id"] for card in before}
        return len(kept - old_ids), len(old_ids - kept)

    def _write_cards(self, collection, cards):
        words = self.conn.execute(
            """SELECT id, language, key, prompt, answer, numeral FROM pilot_card_defaults
               WHERE user_id = ? AND language IN (?, ?)""",
            (self.profile.user_id, self.language, verb_language(self.language)),
        ).fetchall()
        by_id = {word["id"]: dict(word) for word in words}
        by_key = {(word["language"], normalized(word["key"])): word["id"] for word in words}
        kept = set()
        for card in cards:
            key = card["language"], normalized(card["key"])
            word_id = card["id"] or by_key.get(key)
            if word_id is None:
                if card["language"] != self.language:
                    raise GenerationError("A verb form is missing. Cancel and reopen the editor.")
                word = self.profile.store.add_word(
                    self.profile.user_id, card["language"], card["answer"], card["prompt"],
                    initial_skill=SKILL, commit=False, check_duplicate=False,
                )
                word_id = word.id
                by_key[key] = word_id
                by_id[word_id] = {"prompt": word.translation, "answer": word.term, "numeral": None}
            if word_id not in by_id:
                raise GenerationError("A copied card is no longer available. Cancel and reopen the editor.")
            if word_id in kept:
                raise GenerationError("This edit would add the same card twice.")
            kept.add(word_id)
            self._attach(collection, word_id)
            base = by_id[word_id]
            numeral = base["numeral"] if collection[0] == "Numbers" else None
            variants = card.get("variants", ())
            if not variants and (card["prompt"], card["answer"]) == (
                numeral or base["prompt"], base["answer"],
            ):
                self.conn.execute(
                    "DELETE FROM pilot_set_card_text WHERE word_id = ? AND source = ? AND unit = ?",
                    (word_id, *collection),
                )
            else:
                save_card_override(self.conn, word_id, collection, card["prompt"], card["answer"], variants)
            if card.get("example") and card["language"] == self.language:
                fill_word_example(self.conn, word_id, card["prompt"], card["answer"], card["example"])
        return kept

    def create(self, name, cards):
        collection = ("My decks", clean(name, 42))
        with self.conn:
            self.conn.execute("BEGIN IMMEDIATE")
            if collection in self.profile.collections():
                raise GenerationError("A set with that name already exists.")
            entries = {c["verb"]["answer"]: c["verb"] for c in cards if "verb" in c}
            if entries:
                catalog = self.profile.decks
                catalog._install_verbs(self.language, catalog.register_verbs(self.language, entries.values()))
            self._write_cards(collection, cards)
        return collection
