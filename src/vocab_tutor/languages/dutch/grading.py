"""Dutch nouns can be completed in two turns when the article is missing."""

from vocab_tutor.core.text import normalized

ARTICLES = {"de", "het", "een"}
ARTICLE_PROMPT = "Right word. What’s the article? Send it on its own or with the word."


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


def grade(candidates, supplied):
    priority = ("correct", "missing_article", "wrong_article", "incorrect")
    return min(
        (grade_answer(candidate, supplied) for candidate in candidates),
        key=lambda result: priority.index(result[0]),
    )
