import json
from contextlib import closing
from datetime import datetime, timedelta, timezone
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from support import open_profile, save_photo, save_words

from vocab_tutor.core.answers import SKILL
from vocab_tutor.decks.drafts import DeckDraft
from vocab_tutor.decks.editor import SavedDeckEditor
from vocab_tutor.interfaces.menu import Menu
from vocab_tutor.languages.english.verbs import VERBS
from vocab_tutor.languages.verbs import VerbFeedback, verb_language
from vocab_tutor.profile import Profile


class ReviewTests(TestCase):
    def test_mixed_deck_uses_feedback_for_each_card_type(self):
        profile = open_profile(self, "en")
        deck = save_photo(profile)
        cards = SavedDeckEditor(profile).cards(deck)
        word = next(card for card in cards if card["language"] == "en")
        past = next(card for card in cards if card["key"] == "write:past")
        with profile.conn:
            profile.conn.execute("UPDATE fsrs_cards SET due_at = '2100-01-01'")
            profile.conn.executemany("UPDATE fsrs_cards SET due_at = ? WHERE word_id = ?", [
                ("2000-01-01", word["id"]), ("2000-01-02", past["id"]),
            ])

        self.assertIn("походный фонарь", profile.start(deck))
        reply = profile.review_answer("unknown lantern")
        self.assertIsInstance(reply, str)
        self.assertIn("camping lantern", reply)
        self.assertIn("I ___ her a message yesterday.", profile.answer("camping lantern"))

        reply = profile.review_answer("written")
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
        summary = profile.answer("wrote")
        self.assertIn("Ошибок: 2", summary)
        self.assertIn("Ещё учить карточек: 6 из 6", summary)

        with profile.conn:
            profile.conn.execute("UPDATE fsrs_cards SET due_at = '2000-01-01' WHERE word_id = ?", (past["id"],))
        profile.start(deck)
        self.assertIn("✓ Верно.  ◔", profile.answer("wrote"))

    def test_general_review_and_verb_only_use_different_card_filters(self):
        for language in ("nl", "en"):
            with self.subTest(language=language):
                profile = open_profile(self, language)
                deck = save_photo(profile)
                cards = SavedDeckEditor(profile).cards(deck)
                word = next(card for card in cards if card["language"] == language)
                form = next(card for card in cards if card["language"] == verb_language(language))
                with profile.conn:
                    profile.conn.executemany("UPDATE fsrs_cards SET due_at = '2000-01-01' WHERE word_id = ?", [
                        (word["id"],), (form["id"],),
                    ])

                menu = Menu(profile)
                menu.handle("/review")
                self.assertIn(word["id"], profile.session.queue)
                self.assertIn(form["id"], profile.session.queue)
                menu.handle("/stop")
                menu.handle("/verbs")
                self.assertIn(form["id"], profile.session.queue)
                self.assertEqual(
                    {profile.store.get_word(word_id).language for word_id in profile.session.queue},
                    {verb_language(language)},
                )

    def test_dnk_and_buttons_log_a_reveal_and_require_correction(self):
        for language, answer, prompt, commands in (
            ("en", "camping lantern", "походный фонарь", ("  DNK  ", "Не знаю")),
            ("nl", "het eiland", "the island", ("dnk", "Don't know")),
        ):
            for command in commands:
                with self.subTest(language=language, command=command.strip()):
                    profile = open_profile(self, language)
                    deck = save_words(profile, "One card", {"answer": answer, "prompt": prompt})
                    profile.start(deck)
                    menu = Menu(profile)
                    self.assertIn(answer, menu.handle(command))
                    self.assertIsNotNone(profile.session.correction)
                    self.assertIn(answer, menu.handle("dnk"))
                    events = profile.conn.execute("SELECT exercise_type, response_text FROM review_log").fetchall()
                    self.assertEqual([tuple(event) for event in events], [("pilot:revealed", None)])
                    summary = menu.handle(answer)
                    self.assertIn("«Не знаю»: 1" if language == "en" else "Didn't know: 1", summary)
                    self.assertIn("Ошибок: 0" if language == "en" else "Errors: 0", summary)
                    self.assertIsNone(profile.session)

    def test_missing_dutch_article_keeps_the_card_ungraded_across_reopen(self):
        with TemporaryDirectory() as tmp:
            database = Path(tmp) / "profile.sqlite3"
            with closing(Profile(database)) as profile:
                profile.choose_language("nl")
                deck = save_words(profile, "Articles", {"answer": "het eiland", "prompt": "the island"})
                editor = SavedDeckEditor(profile)
                draft = editor.manual(editor.open(deck, []), "варианты 1 het eilandje")
                editor.save(draft, DeckDraft(profile))
                profile.start(deck)
                word_id = profile.session.queue[0]
                before = profile.conn.execute("SELECT * FROM fsrs_cards WHERE word_id = ?", (word_id,)).fetchone()
                prompt = profile.answer("Eilandje!")
                self.assertIn("What’s the article?", prompt)
                self.assertNotIn("het eilandje", prompt)
                self.assertEqual(profile.answer("eilandje"), prompt)
                self.assertEqual(profile.session.shown, 0)
                self.assertEqual(profile.conn.execute("SELECT COUNT(*) FROM review_log").fetchone()[0], 0)
                after = profile.conn.execute("SELECT * FROM fsrs_cards WHERE word_id = ?", (word_id,)).fetchone()
                self.assertEqual(tuple(before), tuple(after))
                profile.pause()

            with closing(Profile(database)) as profile:
                self.assertEqual(profile.start(), prompt)
                summary = profile.answer("Het.")
                self.assertIn("✓ Correct.  ◔", summary)
                self.assertIn("Session complete · 1 attempts", summary)
                self.assertIn("First-try correct: 1 · Errors: 0", summary)
                events = profile.conn.execute("SELECT exercise_type, response_text FROM review_log").fetchall()
                self.assertEqual([tuple(event) for event in events], [("pilot:correct", "het eilandje")])

    def test_dutch_article_followup_grades_the_first_actual_answer(self):
        for answer, outcome, totals in (
            ("het eiland", "correct", "Errors: 0"),
            ("de", "wrong_article", "Errors: 1 · Article errors: 1"),
            ("het strand", "incorrect", "Errors: 1 · Didn't know: 0"),
            ("dnk", "revealed", "Errors: 0 · Didn't know: 1"),
        ):
            with self.subTest(answer=answer):
                profile = open_profile(self, "nl")
                deck = save_words(profile, "Articles", {"answer": "het eiland", "prompt": "the island"})
                profile.start(deck)
                self.assertIn("What’s the article?", profile.answer("eiland"))
                summary = profile.answer(answer)
                if outcome != "correct":
                    self.assertIn("Type this answer to continue", summary)
                    summary = profile.answer("het eiland")
                self.assertIn(totals, summary)
                events = profile.conn.execute("SELECT exercise_type FROM review_log").fetchall()
                self.assertEqual([event[0] for event in events], [f"pilot:{outcome}"])

    def test_summary_uses_spaced_recall_for_the_current_deck(self):
        profile = open_profile(self, "en")
        deck = save_words(profile, "Target",
                          {"answer": "camping lantern", "prompt": "походный фонарь"},
                          {"answer": "road atlas", "prompt": "дорожный атлас"})
        save_words(profile, "Other", {"answer": "compass rose", "prompt": "роза ветров"})
        studied = profile.store.find_word(1, "en", "camping lantern")
        with profile.conn:
            profile.conn.execute("UPDATE fsrs_cards SET due_at = '2100-01-01' WHERE word_id = ?", (studied.id,))
            profile.conn.executemany(
                """INSERT INTO review_log (word_id, reviewed_at, grade, exercise_type, direction)
                   VALUES (?, ?, 2, 'pilot:correct', ?)""",
                [(studied.id, date, SKILL) for date in ("2000-01-01T10:00:00+00:00", "2000-01-03T10:00:00+00:00")],
            )
        self.assertIn("дорожный атлас", profile.start(deck))
        self.assertIn("Ещё учить слов: 1 из 2", profile.answer("road atlas"))

    def test_indicator_uses_spaced_recall_and_resets_after_a_miss(self):
        profile = open_profile(self, "en")
        deck = save_words(profile, "One card", {"answer": "road atlas", "prompt": "дорожный атлас"})
        word = profile.store.find_word(1, "en", "road atlas")
        start = datetime.now(timezone.utc)

        def review_after(hours, answer="road atlas"):
            with profile.conn:
                profile.conn.execute("UPDATE fsrs_cards SET due_at = '2000-01-01' WHERE word_id = ?", (word.id,))
            profile.start(deck)
            with patch("vocab_tutor.storage.store._now", return_value=start + timedelta(hours=hours)):
                return profile.answer(answer)

        for hours, indicator in ((0, "◔"), (12, "◔"), (24, "◑"), (36, "◑"), (48, "◕"), (72, "●"), (96, "●")):
            with self.subTest(hours=hours):
                reply = review_after(hours)
                self.assertIn(f"  {indicator}\n", reply)
                self.assertIn(f"Ещё учить слов: {int(hours < 24)} из 1", reply)

        self.assertIn("  ○\n", review_after(120, "dnk"))
        self.assertIn("Ещё учить слов: 1 из 1", profile.answer("road atlas"))
        self.assertIn("  ◔\n", review_after(144))

    def test_correction_with_an_alternative_answer_survives_reopen(self):
        with TemporaryDirectory() as tmp:
            database = Path(tmp) / "profile.sqlite3"
            with closing(Profile(database)) as profile:
                profile.choose_language("en")
                deck = save_words(profile, "Variants", {"answer": "learned", "prompt": "усвоил (прошедшее)"})
                editor = SavedDeckEditor(profile)
                draft = editor.manual(editor.open(deck, []), "варианты 1 learnt")
                editor.save(draft, DeckDraft(profile))
                profile.start(deck)
                profile.answer("dnk")

            with closing(Profile(database)) as profile:
                self.assertIn("Введи правильный ответ", profile.question())
                self.assertIn("✓ Закрепили", profile.answer("learnt"))
                self.assertIsNone(profile.session)

    def test_old_correction_state_loads_without_alternative_field(self):
        with TemporaryDirectory() as tmp:
            database = Path(tmp) / "profile.sqlite3"
            with closing(Profile(database)) as profile:
                profile.choose_language("en")
                deck = save_words(profile, "Legacy", {"answer": "road atlas", "prompt": "дорожный атлас"})
                profile.start(deck)
                profile.answer("dnk")
                state = json.loads(profile.conn.execute("SELECT state FROM pilot_sessions WHERE user_id = 1").fetchone()[0])
                self.assertNotIn("correction_variants", state)
                with profile.conn:
                    profile.conn.execute("DROP TABLE pilot_set_card_variants")

            with closing(Profile(database)) as profile:
                self.assertEqual(profile.session.correction.variants, ())
                self.assertIn("✓ Закрепили", profile.answer("road atlas"))

    def test_be_lists_both_past_forms_in_first_table(self):
        table = VERBS["be"].card(html=True).split("<pre>", 1)[1].split("</pre>", 1)[0]
        self.assertEqual(table.splitlines()[0].split(), ["V1", "V2", "V3"])
        self.assertEqual(table.splitlines()[1].split(), ["be", "was", "/", "were", "been"])
