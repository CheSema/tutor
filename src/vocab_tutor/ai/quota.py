"""Reserve daily generation capacity before sending work to an AI provider."""

from contextlib import closing
from datetime import datetime, timezone

from vocab_tutor.decks.formats import GenerationError
from vocab_tutor.storage.migrations import connect


class Quota:
    def __init__(self, usage_path):
        self.usage_path = usage_path

    def reserve(self, user_id: int) -> str:
        day = datetime.now(timezone.utc).date().isoformat()
        conn = connect(self.usage_path, "usage")
        try:
            with conn:
                conn.execute("BEGIN IMMEDIATE")
                conn.execute("DELETE FROM generations WHERE day < ?", (day,))
                counts = dict(conn.execute("SELECT user_id, n FROM generations WHERE day = ?", (day,)))
                if counts.get(user_id, 0) >= 10 or sum(counts.values()) >= 40:
                    raise GenerationError("Today's limit for generating new or revised cards has been reached.")
                conn.execute(
                    """INSERT INTO generations VALUES (?, ?, 1)
                       ON CONFLICT(day, user_id) DO UPDATE SET n = n + 1""",
                    (day, user_id),
                )
        finally:
            conn.close()
        return day

    def refund(self, day, user_id):
        with closing(connect(self.usage_path, "usage")) as conn, conn:
            conn.execute(
                "UPDATE generations SET n = n - 1 WHERE day = ? AND user_id = ? AND n > 0",
                (day, user_id),
            )
