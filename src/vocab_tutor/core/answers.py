"""Answer targets shared by first attempts and correction rounds."""

from dataclasses import dataclass

from vocab_tutor.core.text import normalized
from vocab_tutor.languages.dutch import grading as dutch
from vocab_tutor.languages.english import grading as english

LIMIT = 10
SKILL = "production"


@dataclass(frozen=True)
class AnswerTarget:
    text: str
    language: str
    form: str | None = None
    variants: tuple[str, ...] = ()

    def matches(self, supplied: str) -> bool:
        candidates = (self.text, *self.variants)
        if self.language == "nl":
            return dutch.grade(candidates, supplied)[0] == "correct"
        if self.language in ("en", "en-verbs"):
            return english.matches(candidates, supplied, verb=self.language == "en-verbs", form=self.form)
        return any(normalized(supplied) == normalized(candidate) for candidate in candidates)

    def evaluate(self, supplied: str | None):
        if supplied is None:
            return "revealed", None
        if self.language == "nl":
            return dutch.grade((self.text, *self.variants), supplied)
        return ("correct" if self.matches(supplied) else "incorrect"), None
