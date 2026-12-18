"""Optional learner state, kept separate so older clients can read the original profile."""

from datetime import UTC, datetime, timedelta

from vocab_tutor.core.answers import SKILL
from vocab_tutor.languages.verbs import verb_language


def initialize(conn):
    # Additive extension. Never change the existing session or FSRS schema on downgrade.
    conn.execute("""CREATE TABLE IF NOT EXISTS tutor_learning_v1 (
        user_id INTEGER PRIMARY KEY, hints INTEGER NOT NULL DEFAULT 1,
        last_hint TEXT, practice TEXT
    )""")
    conn.execute("""CREATE TABLE IF NOT EXISTS tutor_context_v1 (
        word_id INTEGER PRIMARY KEY REFERENCES words(id) ON DELETE CASCADE,
        source TEXT NOT NULL, unit TEXT NOT NULL
    )""")


def remember_collection(conn, word_id, collection):
    if collection:
        conn.execute("INSERT OR REPLACE INTO tutor_context_v1 VALUES (?,?,?)", (word_id, *collection))
    else:
        conn.execute("DELETE FROM tutor_context_v1 WHERE word_id=?", (word_id,))


def attempts(review, days=30, now=None):
    now = now or datetime.now(UTC)
    language = review.decks.study_language
    return review.conn.execute(
        """SELECT r.word_id, r.reviewed_at, r.grade, r.exercise_type, r.is_practice,
                  c.source, c.unit
           FROM review_log r JOIN words w ON w.id=r.word_id
           LEFT JOIN tutor_context_v1 c ON c.word_id=w.id
           WHERE w.user_id=? AND w.language IN (?,?) AND r.reviewed_at>=? AND r.reviewed_at<=?
             AND ((r.direction=? AND r.is_practice=0 AND r.exercise_type LIKE 'pilot:%')
                  OR (r.is_practice=1 AND r.exercise_type LIKE 'extra:%'))
           ORDER BY r.reviewed_at,r.id""",
        (review.user_id, language, verb_language(language), (now-timedelta(days=days)).isoformat(),
         now.isoformat(), SKILL),
    )


def hints_enabled(profile):
    row = profile.conn.execute("SELECT hints FROM tutor_learning_v1 WHERE user_id=?", (profile.user_id,)).fetchone()
    return row is None or bool(row[0])


def set_hints(profile, enabled):
    with profile.conn:
        profile.conn.execute("""INSERT INTO tutor_learning_v1(user_id,hints) VALUES (?,?)
            ON CONFLICT(user_id) DO UPDATE SET hints=excluded.hints""", (profile.user_id, enabled))


def claim_hint(profile, now):
    with profile.conn:
        return profile.conn.execute(
            """INSERT INTO tutor_learning_v1(user_id,last_hint) VALUES (?,?)
               ON CONFLICT(user_id) DO UPDATE SET last_hint=excluded.last_hint
               WHERE hints AND (last_hint IS NULL OR last_hint<=?)""",
            (profile.user_id, now.isoformat(), (now-timedelta(hours=24)).isoformat()),
        ).rowcount == 1
