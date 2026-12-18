"""Reserve daily generation capacity before sending work to an AI provider."""

import sqlite3
from contextlib import closing
from datetime import datetime, timezone

from vocab_tutor.decks.formats import GenerationError


class Quota:
    def __init__(self, usage_path):
        self.usage_path = usage_path

    def reserve(self, user_id: int) -> str:
        day = datetime.now(timezone.utc).date().isoformat()
        conn = sqlite3.connect(self.usage_path)
        try:
            with conn:
                conn.execute(
                    "CREATE TABLE IF NOT EXISTS generations(day TEXT, user_id INTEGER, n INTEGER,"
                    " PRIMARY KEY(day, user_id))"
                )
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
        with closing(sqlite3.connect(self.usage_path)) as conn, conn:
            conn.execute(
                "UPDATE generations SET n = n - 1 WHERE day = ? AND user_id = ? AND n > 0",
                (day, user_id),
            )
