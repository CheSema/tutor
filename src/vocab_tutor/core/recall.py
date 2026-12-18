"""Evidence of recall from spaced first attempts, independent of FSRS intervals."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta

ONE_DAY = timedelta(days=1)


@dataclass
class Recall:
    successful_reviews: int = 0
    last_counted_at: datetime | None = None

    @property
    def confirmed(self) -> bool:
        return self.successful_reviews >= 2

    def observe(self, reviewed_at: datetime, correct: bool) -> None:
        if not correct:
            self.successful_reviews = 0
            self.last_counted_at = None
        elif self.last_counted_at is None or reviewed_at - self.last_counted_at >= ONE_DAY:
            self.successful_reviews += 1
            self.last_counted_at = reviewed_at


def recall_history(conn, user_id: int, language: str, word_id: int | None = None):
    word_filter = "AND w.id = :word_id" if word_id is not None else ""
    rows = conn.execute(
        f"""SELECT r.word_id, r.reviewed_at, r.grade FROM review_log r
           JOIN words w ON r.word_id = w.id
           WHERE w.user_id = :user_id AND w.language = :language {word_filter}
             AND r.direction = 'production' AND r.is_practice = 0 AND r.exercise_type LIKE 'pilot:%'
           ORDER BY r.reviewed_at, r.id""",
        {"user_id": user_id, "language": language, "word_id": word_id},
    )
    evidence: dict[int, Recall] = {}
    for row in rows:
        recall = evidence.setdefault(row["word_id"], Recall())
        recall.observe(datetime.fromisoformat(row["reviewed_at"]), row["grade"] >= 2)
    return evidence


def confirmed_word_ids(conn, user_id: int, language: str) -> set[int]:
    return {
        word_id
        for word_id, recall in recall_history(conn, user_id, language).items()
        if recall.confirmed
    }
