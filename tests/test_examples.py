from contextlib import closing, nullcontext
from dataclasses import replace
from datetime import datetime, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import patch

from support import open_profile, photo_draft, save_words

from vocab_tutor.ai.examples import fill_examples
from vocab_tutor.core.answers import SKILL
from vocab_tutor.decks.drafts import DeckDraft
from vocab_tutor.decks.editor import SavedDeckEditor
from vocab_tutor.decks.examples import fill_word_example
from vocab_tutor.decks.formats import validate_photo_deck
from vocab_tutor.languages.dutch.verbs import VERBS_BY_LEMMA, additional_tenses, conjugation_card
from vocab_tutor.languages.verbs import VerbFeedback
from vocab_tutor.profile import Profile


class ExampleTests(TestCase):
    def test_saved_example_appears_after_error_or_reveal_on_both_courses(self):
        for language, answer, prompt, sentence, label, mistake, schedule_note in (
            ("nl", "de fiets", "the bicycle", "Ik pak de fiets.", "Example", "het", "scheduled for a later round"),
            ("en", "storybook", "книга сказок", "I read a storybook.", "Пример", "dnk", "вернётся в одном из следующих подходов"),
        ):
            with self.subTest(language=language):
                profile = open_profile(self, language)
                deck = save_words(profile, "Examples", {"answer": answer, "prompt": prompt, "example": sentence})
                question = profile.start(deck)
                self.assertNotIn(sentence, question)
                if language == "nl":
                    followup = profile.answer("fiets")
                    self.assertIn("What’s the article?", followup)
                    self.assertNotIn(answer, followup)
                    self.assertNotIn(sentence, followup)
                feedback = profile.answer(mistake)
                self.assertIn(f"{label} · {sentence}", feedback)
                self.assertIn(answer, feedback)
                self.assertNotIn(schedule_note, feedback)
                self.assertIsNotNone(profile.session.correction)
                self.assertNotIn(sentence, profile.answer(answer))

    def test_correct_review_shows_example_without_schedule_and_keeps_fsrs(self):
        for language, answer, prompt, sentence, label, schedule_note in (
            ("nl", "de fiets", "the bicycle", "Ik pak de fiets.", "Example", "Another check is scheduled"),
            ("en", "storybook", "книга сказок", "I read a storybook.", "Пример", "Следующая проверка"),
        ):
            with self.subTest(language=language):
                profile = open_profile(self, language)
                deck = save_words(profile, "Examples", {"answer": answer, "prompt": prompt, "example": sentence})
                profile.start(deck)
                profile.answer("dnk")
                profile.answer(answer)

                word = profile.store.find_word(1, language, answer)
                with profile.conn:
                    profile.conn.execute("UPDATE fsrs_cards SET due_at = '2000-01-01' WHERE word_id = ?", (word.id,))
                self.assertIn(prompt, profile.start(deck))
                reply = profile.answer(answer)
                self.assertIn(f"{label} · {sentence}", reply)
                self.assertNotIn(schedule_note, reply)

                events = profile.conn.execute(
                    "SELECT exercise_type, reviewed_at FROM review_log WHERE word_id = ? ORDER BY id", (word.id,),
                ).fetchall()
                self.assertEqual([event["exercise_type"] for event in events], ["pilot:revealed", "pilot:correct"])
                due_at, = profile.conn.execute(
                    "SELECT due_at FROM fsrs_cards WHERE word_id = ? AND direction = ?", (word.id, SKILL),
                ).fetchone()
                self.assertGreaterEqual(datetime.fromisoformat(due_at),
                                        datetime.fromisoformat(events[-1]["reviewed_at"]) + timedelta(days=1))

    def test_word_edit_requires_example_for_current_wording(self):
        profile = open_profile(self, "en")
        deck = save_words(profile, "Saved", {
            "answer": "storybook", "prompt": "книга сказок", "example": "I read a storybook.",
        })
        editor = SavedDeckEditor(profile)
        draft = editor.apply(editor.open(deck, []), {"replace": [{
            "index": 1, "prompt": "блокнот", "answer": "notebook", "example": "Here is my notebook.",
        }]})
        editor.save(draft, DeckDraft(profile))
        profile.start(deck)
        self.assertIn("Here is my notebook.", profile.answer("dnk"))

    def test_dutch_error_shows_english_translation_forms_before_other_tables(self):
        profile = open_profile(self, "nl")
        profile.seed_verbs()
        with profile.conn:
            profile.conn.execute("UPDATE fsrs_cards SET due_at = '2100-01-01'")
            profile.conn.execute("UPDATE fsrs_cards SET due_at = '2000-01-01' WHERE word_id IN (SELECT id FROM words WHERE term = 'gaan:past')")
        profile.start(verbs=True)
        reply = profile.review_answer("wrong")
        self.assertIsInstance(reply, VerbFeedback)
        html = reply.card_text(html=True)
        english = html.split("<pre>", 2)[1].split("</pre>", 1)[0].splitlines()
        self.assertEqual(english[0].split(), ["V1", "V2", "V3"])
        self.assertEqual(english[1].split(), ["go", "went", "gone"])
        self.assertLess(html.index("English forms"), html.index("Simple past"))
        self.assertIn("was / were", conjugation_card(VERBS_BY_LEMMA["zijn"]))

    def test_dutch_paired_tense_tables_keep_wrapped_words_in_their_columns(self):
        verb = VERBS_BY_LEMMA["hebben"]
        html = conjugation_card(verb, html=True) + additional_tenses(verb, html=True)
        tables = [block.partition("</pre>")[0].splitlines() for block in html.split("<pre>")[1:]]
        self.assertEqual(len(tables), 5)
        for table, left_label, right_label, left_form, right_form in (
            (tables[2], "Perfect", "Past perfect", "hebben gehad", "hadden gehad"),
            (tables[3], "Future", "Future perfect", "zullen hebben", "zullen gehad hebben"),
            (tables[4], "Conditional", "Conditional perfect", "zouden hebben", "zouden gehad hebben"),
        ):
            with self.subTest(tense=right_label):
                self.assertLessEqual(max(map(len, table)), 38)
                self.assertEqual(table[0][15:26].strip(), left_label)
                self.assertEqual(" ".join(line[27:].strip() for line in table[:2]), right_label)
                plural = table[next(i for i, line in enumerate(table) if line.startswith("wij/jullie/zij")):]
                self.assertTrue(all(not line[:14].strip() for line in plural[1:]))
                self.assertEqual(" ".join(line[15:26].strip() for line in plural[:2]), left_form)
                self.assertEqual(" ".join(line[27:].strip() for line in plural), right_form)

    def test_dutch_tense_tables_wrap_words_longer_than_a_column(self):
        verb = replace(VERBS_BY_LEMMA["schrijven"], lemma="terugschrijven",
                       perfect=("Ik ___ het ___.", "heb teruggeschreven"))
        card = conjugation_card(verb, html=True)
        table = card.rsplit("<pre>", 1)[1].partition("</pre>")[0].splitlines()
        self.assertLessEqual(max(map(len, table)), 38)
        plural = table[next(i for i, line in enumerate(table) if line.startswith("wij/jullie/zij")):]
        self.assertEqual("".join(line[27:].strip() for line in plural), "hadden teruggeschreven")

    def test_generated_dutch_verb_keeps_forms_of_english_phrase(self):
        profile = open_profile(self, "nl")
        draft = photo_draft("nl")
        draft["photo_verbs"][0]["english_forms"] = {
            "base": "get up", "past": "got up", "participle": "gotten up",
        }
        draft = validate_photo_deck(draft, "nl")
        DeckDraft(profile).save("nl", draft)
        profile.start(("AI decks", draft["name"]))
        self.assertIn("het eiland", profile.question() + profile.answer("dnk"))
        profile.answer("het eiland")
        reply = profile.review_answer("wrong")
        english = reply.card_text(html=True).split("<pre>", 2)[1].split("</pre>", 1)[0]
        self.assertIn("gotten up", english)

    def test_worker_deduplicates_profiles_and_preserves_existing_history(self):
        with TemporaryDirectory() as tmp:
            paths = [Path(tmp) / name for name in ("owner.sqlite3", "guest.sqlite3")]
            for path in paths:
                with closing(Profile(path)) as profile:
                    profile.choose_language("nl")
                    deck = save_words(profile, "Samples", {"answer": "de fiets", "prompt": "the bicycle"})
                    profile.start(deck)
                    profile.answer("dnk")
            requests = []

            def examples(language, pairs):
                requests.append((language, pairs))
                return {0: "Ik pak de fiets."}

            executor = SimpleNamespace(map=map)
            with patch("vocab_tutor.ai.examples.ThreadPoolExecutor", return_value=nullcontext(executor)):
                self.assertEqual(fill_examples(paths, SimpleNamespace(generate_word_examples=examples), 1), (2, 0))
            self.assertEqual(requests, [("nl", [("the bicycle", "de fiets")])])
            for path in paths:
                with closing(Profile(path)) as profile:
                    word = profile.store.find_word(1, "nl", "de fiets")
                    self.assertEqual(word.example, "Ik pak de fiets.")
                    self.assertEqual(profile.conn.execute("SELECT COUNT(*) FROM review_log").fetchone()[0], 1)

    def test_old_example_is_invalidated_on_dictionary_edit(self):
        profile = open_profile(self, "nl")
        save_words(profile, "Samples", {"answer": "de fiets", "prompt": "the bicycle", "example": "Ik pak de fiets."})
        word = profile.store.find_word(1, "nl", "de fiets")
        with profile.conn:
            profile.conn.execute("UPDATE words SET term = 'de auto', translation = 'the car' WHERE id = ?", (word.id,))
            self.assertEqual(fill_word_example(profile.conn, word.id, "the bicycle", "de fiets", "Ik pak de fiets."), 0)
        self.assertIsNone(profile.store.get_word(word.id).example)
