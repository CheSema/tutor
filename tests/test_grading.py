from unittest import TestCase

from vocab_tutor.core.answers import AnswerTarget


class GradingTests(TestCase):
    def test_variant_with_exact_match_wins_over_article_prompt(self):
        target = AnswerTarget("de fiets", "nl", variants=("fiets",))
        self.assertEqual(target.evaluate("Fiets!")[0], "correct")

    def test_dutch_article_errors_are_distinct(self):
        target = AnswerTarget("het raam", "nl")
        self.assertEqual(target.evaluate("raam")[0], "missing_article")
        self.assertEqual(target.evaluate("de raam")[0], "wrong_article")
        self.assertEqual(target.evaluate(None)[0], "revealed")

    def test_english_infinitive_marker_is_specific_to_the_form(self):
        self.assertTrue(AnswerTarget("write", "en-verbs", "infinitive").matches("to write"))
        self.assertFalse(AnswerTarget("wrote", "en-verbs", "past").matches("to wrote"))
        self.assertTrue(AnswerTarget("to write", "en").matches("write"))
