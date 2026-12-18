import json
from contextlib import closing
from datetime import datetime, timedelta, timezone
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from vocab_tutor.deck_drafts import DeckDraft
from vocab_tutor.dutch_pilot import DutchPilot
from vocab_tutor.english_verbs import VERBS
from vocab_tutor.pilot_cards import SKILL
from vocab_tutor.pilot_menu import PilotMenu
from vocab_tutor.saved_decks import SavedDeckEditor
from vocab_tutor.verb_cards import VerbFeedback, verb_language

from support import open_profile, save_photo, save_words


class ReviewTests(TestCase):
    def test_mixed_deck_uses_feedback_for_each_card_type(self):
        pilot = open_profile(self, "en")
        deck = save_photo(pilot)
        cards = SavedDeckEditor(pilot).cards(deck)
        word = next(card for card in cards if card["language"] == "en")
        past = next(card for card in cards if card["key"] == "write:past")
        with pilot.conn:
            pilot.conn.execute("UPDATE fsrs_cards SET due_at = '2100-01-01'")
            pilot.conn.executemany("UPDATE fsrs_cards SET due_at = ? WHERE word_id = ?", [
                ("2000-01-01", word["id"]), ("2000-01-02", past["id"]),
            ])

        self.assertIn("походный фонарь", pilot.start(deck))
        reply = pilot.review_answer("unknown lantern")
        self.assertIsInstance(reply, str)
        self.assertIn("camping lantern", reply)
        self.assertIn("I ___ her a message yesterday.", pilot.answer("camping lantern"))

        reply = pilot.review_answer("written")
        self.assertIsInstance(reply, VerbFeedback)
        html = reply.card_text(html=True)
        self.assertTrue(html.splitlines()[0].endswith("  ○"))
        self.assertIn("Твой ответ: written (V3)", html)
        self.assertIn("Нужная форма: V2", html)
        self.assertIn("I wrote yesterday.", html)
        tables = html.split("<pre>")
        self.assertEqual(len(tables), 4)
        first_table = tables[1].split("</pre>", 1)[0].splitlines()
        self.assertEqual(first_table[0].split(), ["V1", "V2", "V3"])
        self.assertEqual(first_table[1].split(), ["write", "wrote", "written"])
        summary = pilot.answer("wrote")
        self.assertIn("Ошибок: 2", summary)
        self.assertIn("Ещё учить карточек: 6 из 6", summary)

        with pilot.conn:
            pilot.conn.execute("UPDATE fsrs_cards SET due_at = '2000-01-01' WHERE word_id = ?", (past["id"],))
        pilot.start(deck)
        self.assertIn("✓ Верно.  ◔", pilot.answer("wrote"))

    def test_general_review_and_verb_only_use_different_card_filters(self):
        for language in ("nl", "en"):
            with self.subTest(language=language):
                pilot = open_profile(self, language)
                deck = save_photo(pilot)
                cards = SavedDeckEditor(pilot).cards(deck)
                word = next(card for card in cards if card["language"] == language)
                form = next(card for card in cards if card["language"] == verb_language(language))
                with pilot.conn:
                    pilot.conn.executemany("UPDATE fsrs_cards SET due_at = '2000-01-01' WHERE word_id = ?", [
                        (word["id"],), (form["id"],),
                    ])

                menu = PilotMenu(pilot)
                menu.handle("/review")
                self.assertIn(word["id"], pilot.session.queue)
                self.assertIn(form["id"], pilot.session.queue)
                menu.handle("/stop")
                menu.handle("/verbs")
                self.assertIn(form["id"], pilot.session.queue)
                self.assertEqual(
                    {pilot.store.get_word(word_id).language for word_id in pilot.session.queue},
                    {verb_language(language)},
                )

    def test_dnk_and_buttons_log_a_reveal_and_require_correction(self):
        for language, answer, prompt, commands in (
            ("en", "camping lantern", "походный фонарь", ("  DNK  ", "Не знаю")),
            ("nl", "het eiland", "the island", ("dnk", "Don't know")),
        ):
            for command in commands:
                with self.subTest(language=language, command=command.strip()):
                    pilot = open_profile(self, language)
                    deck = save_words(pilot, "One card", {"answer": answer, "prompt": prompt})
                    pilot.start(deck)
                    menu = PilotMenu(pilot)
                    self.assertIn(answer, menu.handle(command))
                    self.assertIsNotNone(pilot.session.correction)
                    self.assertIn(answer, menu.handle("dnk"))
                    events = pilot.conn.execute("SELECT exercise_type, response_text FROM review_log").fetchall()
                    self.assertEqual([tuple(event) for event in events], [("pilot:revealed", None)])
                    summary = menu.handle(answer)
                    self.assertIn("«Не знаю»: 1" if language == "en" else "Didn't know: 1", summary)
                    self.assertIn("Ошибок: 0" if language == "en" else "Errors: 0", summary)
                    self.assertIsNone(pilot.session)

    def test_missing_dutch_article_keeps_the_card_ungraded_across_reopen(self):
        with TemporaryDirectory() as tmp:
            database = Path(tmp) / "profile.sqlite3"
            with closing(DutchPilot(database)) as pilot:
                pilot.choose_language("nl")
                deck = save_words(pilot, "Articles", {"answer": "het eiland", "prompt": "the island"})
                editor = SavedDeckEditor(pilot)
                draft = editor.manual(editor.open(deck, []), "варианты 1 het eilandje")
                editor.save(draft, DeckDraft(pilot))
                pilot.start(deck)
                word_id = pilot.session.queue[0]
                before = pilot.conn.execute("SELECT * FROM fsrs_cards WHERE word_id = ?", (word_id,)).fetchone()
                prompt = pilot.answer("Eilandje!")
                self.assertIn("What’s the article?", prompt)
                self.assertNotIn("het eilandje", prompt)
                self.assertEqual(pilot.answer("eilandje"), prompt)
                self.assertEqual(pilot.session.shown, 0)
                self.assertEqual(pilot.conn.execute("SELECT COUNT(*) FROM review_log").fetchone()[0], 0)
                after = pilot.conn.execute("SELECT * FROM fsrs_cards WHERE word_id = ?", (word_id,)).fetchone()
                self.assertEqual(tuple(before), tuple(after))
                pilot.pause()

            with closing(DutchPilot(database)) as pilot:
                self.assertEqual(pilot.start(), prompt)
                summary = pilot.answer("Het.")
                self.assertIn("✓ Correct.  ◔", summary)
                self.assertIn("Session complete · 1 attempts", summary)
                self.assertIn("First-try correct: 1 · Errors: 0", summary)
                events = pilot.conn.execute("SELECT exercise_type, response_text FROM review_log").fetchall()
                self.assertEqual([tuple(event) for event in events], [("pilot:correct", "het eilandje")])

    def test_dutch_article_followup_grades_the_first_actual_answer(self):
        for answer, outcome, totals in (
            ("het eiland", "correct", "Errors: 0"),
            ("de", "wrong_article", "Errors: 1 · Article errors: 1"),
            ("het strand", "incorrect", "Errors: 1 · Didn't know: 0"),
            ("dnk", "revealed", "Errors: 0 · Didn't know: 1"),
        ):
            with self.subTest(answer=answer):
                pilot = open_profile(self, "nl")
                deck = save_words(pilot, "Articles", {"answer": "het eiland", "prompt": "the island"})
                pilot.start(deck)
                self.assertIn("What’s the article?", pilot.answer("eiland"))
                summary = pilot.answer(answer)
                if outcome != "correct":
                    self.assertIn("Type this answer to continue", summary)
                    summary = pilot.answer("het eiland")
                self.assertIn(totals, summary)
                events = pilot.conn.execute("SELECT exercise_type FROM review_log").fetchall()
                self.assertEqual([event[0] for event in events], [f"pilot:{outcome}"])

    def test_summary_uses_spaced_recall_for_the_current_deck(self):
        pilot = open_profile(self, "en")
        deck = save_words(pilot, "Target",
                          {"answer": "camping lantern", "prompt": "походный фонарь"},
                          {"answer": "road atlas", "prompt": "дорожный атлас"})
        save_words(pilot, "Other", {"answer": "compass rose", "prompt": "роза ветров"})
        studied = pilot.store.find_word(1, "en", "camping lantern")
        with pilot.conn:
            pilot.conn.execute("UPDATE fsrs_cards SET due_at = '2100-01-01' WHERE word_id = ?", (studied.id,))
            pilot.conn.executemany(
                """INSERT INTO review_log (word_id, reviewed_at, grade, exercise_type, direction)
                   VALUES (?, ?, 2, 'pilot:correct', ?)""",
                [(studied.id, date, SKILL) for date in ("2000-01-01T10:00:00+00:00", "2000-01-03T10:00:00+00:00")],
            )
        self.assertIn("дорожный атлас", pilot.start(deck))
        self.assertIn("Ещё учить слов: 1 из 2", pilot.answer("road atlas"))

    def test_indicator_uses_spaced_recall_and_resets_after_a_miss(self):
        pilot = open_profile(self, "en")
        deck = save_words(pilot, "One card", {"answer": "road atlas", "prompt": "дорожный атлас"})
        word = pilot.store.find_word(1, "en", "road atlas")
        start = datetime.now(timezone.utc)

        def review_after(hours, answer="road atlas"):
            with pilot.conn:
                pilot.conn.execute("UPDATE fsrs_cards SET due_at = '2000-01-01' WHERE word_id = ?", (word.id,))
            pilot.start(deck)
            with patch("vocab_tutor.backend._now", return_value=start + timedelta(hours=hours)):
                return pilot.answer(answer)

        for hours, indicator in ((0, "◔"), (12, "◔"), (24, "◑"), (36, "◑"), (48, "◕"), (72, "●"), (96, "●")):
            with self.subTest(hours=hours):
                reply = review_after(hours)
                self.assertIn(f"  {indicator}\n", reply)
                self.assertIn(f"Ещё учить слов: {int(hours < 24)} из 1", reply)

        self.assertIn("  ○\n", review_after(120, "dnk"))
        self.assertIn("Ещё учить слов: 1 из 1", pilot.answer("road atlas"))
        self.assertIn("  ◔\n", review_after(144))

    def test_correction_with_an_alternative_answer_survives_reopen(self):
        with TemporaryDirectory() as tmp:
            database = Path(tmp) / "profile.sqlite3"
            with closing(DutchPilot(database)) as pilot:
                pilot.choose_language("en")
                deck = save_words(pilot, "Variants", {"answer": "learned", "prompt": "усвоил (прошедшее)"})
                editor = SavedDeckEditor(pilot)
                draft = editor.manual(editor.open(deck, []), "варианты 1 learnt")
                editor.save(draft, DeckDraft(pilot))
                pilot.start(deck)
                pilot.answer("dnk")

            with closing(DutchPilot(database)) as pilot:
                self.assertIn("Введи правильный ответ", pilot.question())
                self.assertIn("✓ Закрепили", pilot.answer("learnt"))
                self.assertIsNone(pilot.session)

    def test_old_correction_state_loads_without_alternative_field(self):
        with TemporaryDirectory() as tmp:
            database = Path(tmp) / "profile.sqlite3"
            with closing(DutchPilot(database)) as pilot:
                pilot.choose_language("en")
                deck = save_words(pilot, "Legacy", {"answer": "road atlas", "prompt": "дорожный атлас"})
                pilot.start(deck)
                pilot.answer("dnk")
                state = json.loads(pilot.conn.execute("SELECT state FROM pilot_sessions WHERE user_id = 1").fetchone()[0])
                self.assertNotIn("correction_variants", state)
                with pilot.conn:
                    pilot.conn.execute("DROP TABLE pilot_set_card_variants")

            with closing(DutchPilot(database)) as pilot:
                self.assertEqual(pilot.session.correction.variants, ())
                self.assertIn("✓ Закрепили", pilot.answer("road atlas"))

    def test_be_lists_both_past_forms_in_first_table(self):
        table = VERBS["be"].card(html=True).split("<pre>", 1)[1].split("</pre>", 1)[0]
        self.assertEqual(table.splitlines()[0].split(), ["V1", "V2", "V3"])
        self.assertEqual(table.splitlines()[1].split(), ["be", "was", "/", "were", "been"])
