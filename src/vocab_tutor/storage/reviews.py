"""Review queries and round persistence on the profile transaction."""

import json
from collections import Counter, deque
from dataclasses import asdict

from vocab_tutor.core.answers import SKILL, AnswerTarget
from vocab_tutor.core.session import Session
from vocab_tutor.languages.verbs import verb_language
from vocab_tutor.storage.cards import ACTIVE_VERB
from vocab_tutor.storage.store import _iso, _now


class ReviewStore:
    def __init__(self, conn, user_id):
        self.conn = conn
        self.user_id = user_id

    def load_session(self) -> Session | None:
        row = self.conn.execute(
            "SELECT state FROM pilot_sessions WHERE user_id = ?", (self.user_id,),
        ).fetchone()
        if not row:
            row = self.conn.execute(
                "SELECT practice AS state FROM tutor_learning_v1 WHERE user_id=? AND practice IS NOT NULL",
                (self.user_id,),
            ).fetchone()
        if not row:
            return None
        state = json.loads(row["state"])
        correction = state.get("correction")
        target = None
        if correction is not None:
            target = AnswerTarget(**correction, variants=tuple(state.get("correction_variants", ())))
        return Session(
            queue=deque(state["queue"]), shown=state["shown"], paused=state["paused"],
            seen=set(state["seen"]), counts=Counter(state["counts"]),
            verbs=state.get("verbs", False), numeric=state.get("numeric", False),
            collection=tuple(state["collection"]) if state.get("collection") else None,
            mode=state.get("mode", ""), tasks=state.get("tasks", {}),
            correction=target, article_word=state.get("article_word"),
        )

    def save_session(self, session: Session | None) -> None:
        if not session or not session.mode:
            self.conn.execute("UPDATE tutor_learning_v1 SET practice=NULL WHERE user_id=? AND practice IS NOT NULL",
                              (self.user_id,))
        if session is None:
            self.conn.execute("DELETE FROM pilot_sessions WHERE user_id = ?", (self.user_id,))
            return
        state = {
            "queue": list(session.queue), "shown": session.shown, "paused": session.paused,
            "seen": sorted(session.seen), "counts": dict(session.counts),
            "verbs": session.verbs, "numeric": session.numeric, "collection": session.collection,
        }
        if session.article_word is not None:
            state["article_word"] = session.article_word
        if session.correction is not None:
            correction = asdict(session.correction)
            variants = correction.pop("variants")
            state["correction"] = correction
            if variants:
                state["correction_variants"] = variants
        if session.mode:
            state.update(mode=session.mode, tasks=session.tasks)
            self.conn.execute(
                """INSERT INTO tutor_learning_v1(user_id,practice) VALUES (?,?)
                   ON CONFLICT(user_id) DO UPDATE SET practice=excluded.practice""",
                (self.user_id, json.dumps(state)),
            )
            return
        self.conn.execute(
            """INSERT INTO pilot_sessions (user_id, state) VALUES (?, ?)
               ON CONFLICT (user_id) DO UPDATE SET state = excluded.state""",
            (self.user_id, json.dumps(state)),
        )

    def available(self, language, collection: tuple[str, str] | None = None, *,
                   verbs_only: bool = False, due_only: bool = True, limit: int = -1):
        source, unit = collection if collection else (None, None)
        cutoff = _iso(_now()) if due_only else None
        forms = verb_language(language)
        return self.conn.execute(
            f"""SELECT f.word_id, f.reps, f.due_at, w.language FROM fsrs_cards f
                JOIN words w ON w.id = f.word_id
                LEFT JOIN pilot_verb_forms v ON v.word_id = w.id
                WHERE w.user_id = :user_id AND w.language IN (:words, :forms)
                  AND (w.language = :language OR v.word_id IS NOT NULL)
                  AND f.direction = :skill AND (:cutoff IS NULL OR f.due_at <= :cutoff)
                  AND (
                      EXISTS (SELECT 1 FROM pilot_sources p WHERE p.word_id = w.id
                              AND (:source IS NULL OR (p.source = :source AND p.unit = :unit)))
                      OR (:source IS NULL AND v.word_id IS NOT NULL AND {ACTIVE_VERB})
                  )
                ORDER BY f.reps = 0, f.lapses DESC, f.due_at, f.word_id
                LIMIT :limit""",
            {"user_id": self.user_id, "words": forms if verbs_only else language, "forms": forms,
             "language": language, "skill": SKILL, "cutoff": cutoff, "source": source, "unit": unit, "limit": limit},
        ).fetchall()

    def verbs(self, stored_language):
        return self.conn.execute(
            f"""SELECT v.form, v.word_id FROM pilot_verb_forms v
                JOIN words w ON w.id = v.word_id WHERE w.user_id = ? AND w.language = ?
                AND {ACTIVE_VERB}""",
            (self.user_id, stored_language),
        ).fetchall()

    def counts(self, language):
        rows = self.conn.execute(
            """SELECT r.exercise_type, COUNT(*) AS n FROM review_log r
               JOIN words w ON w.id = r.word_id WHERE w.user_id = ? AND w.language = ?
                 AND r.direction = ? AND r.exercise_type LIKE 'pilot:%'
               GROUP BY r.exercise_type""",
            (self.user_id, language, SKILL),
        )
        return {r["exercise_type"]: r["n"] for r in rows}

    def related_forms(self, language, lemma):
        rows = self.conn.execute(
            "SELECT id FROM words WHERE user_id = ? AND language = ? AND term LIKE ?",
            (self.user_id, language, f"{lemma}:%"),
        )
        return {row["id"] for row in rows}
