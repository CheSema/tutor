"""Allow the English infinitive marker only on suitable cards."""

from vocab_tutor.core.text import normalized


def matches(candidates, supplied, *, verb, form):
    answer = normalized(supplied)
    expected = tuple(normalized(candidate) for candidate in candidates)
    if verb and form == "infinitive":
        return any(answer.removeprefix("to ") == candidate.removeprefix("to ") for candidate in expected)
    if not verb:
        return any(answer in (candidate, candidate.removeprefix("to ")) for candidate in expected)
    return answer in expected
