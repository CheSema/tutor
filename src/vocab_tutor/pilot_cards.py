"""Shared pilot card normalization, grading and review constants."""

import unicodedata
from dataclasses import dataclass

LIMIT = 10
SKILL = "production"
ARTICLES = {"de", "het", "een"}
ARTICLE_PROMPT = "Right word. What’s the article? Send it on its own or with the word."


def normalized(text: str) -> str:
    text = unicodedata.normalize("NFC", text).casefold().strip().rstrip(".!?").strip()
    return " ".join(text.split())


def grade_answer(expected: str, supplied: str) -> tuple[str, str]:
    answer = normalized(supplied)
    target = normalized(expected)
    if answer == target or (target == "één" and answer == "een"):
        return "correct", "✓ Correct."
    article, separator, noun = target.partition(" ")
    if separator and article in ARTICLES:
        if answer == noun:
            return "missing_article", ARTICLE_PROMPT
        other, _, rest = answer.partition(" ")
        if other in ARTICLES and rest == noun:
            return "wrong_article", f"Right word. Use {article}: {expected}."
    return "incorrect", f"Answer: {expected}."


@dataclass(frozen=True)
class AnswerTarget:
    text: str
    language: str
    form: str | None = None
    variants: tuple[str, ...] = ()

    def grade_dutch(self, supplied: str) -> tuple[str, str]:
        priority = ("correct", "missing_article", "wrong_article", "incorrect")
        return min(
            (grade_answer(candidate, supplied) for candidate in (self.text, *self.variants)),
            key=lambda result: priority.index(result[0]),
        )

    def matches(self, supplied: str) -> bool:
        candidates = (self.text, *self.variants)
        if self.language == "nl":
            return any(grade_answer(candidate, supplied)[0] == "correct" for candidate in candidates)
        answer = normalized(supplied)
        expected = tuple(normalized(candidate) for candidate in candidates)
        if self.language == "en-verbs" and self.form == "infinitive":
            return any(answer.removeprefix("to ") == candidate.removeprefix("to ") for candidate in expected)
        if self.language == "en":
            return any(answer in (candidate, candidate.removeprefix("to ")) for candidate in expected)
        return answer in expected
