"""State of a learner's current round."""

from collections import Counter, deque
from dataclasses import dataclass, field

from vocab_tutor.core.answers import AnswerTarget


@dataclass
class Session:
    queue: deque[int]
    shown: int = 0
    paused: bool = False
    seen: set[int] = field(default_factory=set)
    counts: Counter[str] = field(default_factory=Counter)
    verbs: bool = False
    numeric: bool = False
    collection: tuple[str, str] | None = None
    correction: AnswerTarget | None = None
    article_word: str | None = None
    mode: str = ""
    tasks: dict = field(default_factory=dict)
