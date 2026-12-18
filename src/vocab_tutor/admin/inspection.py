"""Read-only statistics for the owner's Tutor administration commands."""

from __future__ import annotations

import sqlite3
from contextlib import closing
from datetime import datetime, timedelta, timezone
from pathlib import Path

from vocab_tutor.admin.registry import ACCESS_LABELS, AMSTERDAM, access_status, display_label
from vocab_tutor.core.recall import confirmed_word_ids
from vocab_tutor.decks.publish import NUMBERS
from vocab_tutor.storage.cards import ACTIVE_VERB

PAGE_SIZE = 6
LANGUAGES = {"nl": "NL", "en": "EN", "nl-verbs": "глаголы NL", "en-verbs": "глаголы EN"}
STATUS_ORDER = {"pending": 0, "approved": 1, "blocked": 2}


def describe_guest(row):
    seen = datetime.fromisoformat(row["last_seen"]).astimezone(AMSTERDAM) if row["last_seen"] else None
    last_seen = f"{seen:%d.%m.%Y %H:%M}" if seen else "нет данных"
    return f"{display_label(row)} · {ACCESS_LABELS[access_status(row)]}\nПоследний визит: {last_seen}"


def profile_stats(path: Path, user_id: int) -> str:
    if not path.is_file():
        return "Ответов: 0 · подтверждённых карточек: 0\nЛичные колоды: 0 · карточки в них: 0"
    cutoff = (datetime.now(timezone.utc) - timedelta(days=7)).isoformat()
    with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True, timeout=2)) as db:
        db.row_factory = sqlite3.Row
        db.execute("BEGIN")
        counts = db.execute(
            """SELECT COUNT(*) AS total,
                      COUNT(CASE WHEN r.reviewed_at >= ? THEN 1 END) AS recent
               FROM review_log r JOIN words w ON w.id = r.word_id WHERE w.user_id = ?""",
            (cutoff, user_id),
        ).fetchone()
        personal = db.execute(
            """SELECT COUNT(DISTINCT p.word_id) AS cards FROM pilot_sources p
               JOIN words w ON w.id = p.word_id WHERE w.user_id = ? AND (
                 source IN ('AI decks', 'AI verb decks')
                 OR (source = ? AND unit != ?)
               )""",
            (user_id, *NUMBERS),
        ).fetchone()["cards"]
        decks = db.execute(
            """SELECT COUNT(*) FROM (
                 SELECT DISTINCT w.language, p.source, p.unit FROM pilot_sources p
                 JOIN words w ON w.id = p.word_id WHERE w.user_id = ? AND (
                   source IN ('AI decks', 'AI verb decks')
                   OR (source = ? AND unit != ?)
                 )
               )""",
            (user_id, *NUMBERS),
        ).fetchone()[0]
        active = {language: set() for language in LANGUAGES}
        for row in db.execute(
            f"""SELECT w.id, w.language FROM words w
                LEFT JOIN pilot_verb_forms v ON v.word_id = w.id
                WHERE w.user_id = ? AND (
                  (w.language IN ('nl', 'en')
                   AND EXISTS (SELECT 1 FROM pilot_sources p WHERE p.word_id = w.id))
                  OR (w.language IN ('nl-verbs', 'en-verbs') AND v.word_id IS NOT NULL AND {ACTIVE_VERB})
                )""",
            (user_id,),
        ):
            active[row["language"]].add(row["id"])
        progress = [
            f"{LANGUAGES[language]} {len(ids & confirmed_word_ids(db, user_id, language))}/{len(ids)}"
            for language, ids in active.items() if ids
        ]
    confirmed = ", ".join(progress) or "0"
    return (f"Ответов: {counts['recent']} за 7 дней · {counts['total']} всего\n"
            f"Подтверждено: {confirmed}\n"
            f"Личные колоды: {decks} · уникальные карточки в них: {personal}")


def inspect_guests(admin, directory: Path, action: str, argument: int | None, *, external=False):
    if action == "profile":
        row = admin.get(argument)
        if row is None:
            return None
        return describe_guest(row) + "\n" + profile_stats(directory / f"{row['id']}.sqlite3", row["id"])
    page = argument or 1
    users = admin.conn.execute("SELECT * FROM guests ORDER BY id").fetchall()
    users.sort(key=lambda row: STATUS_ORDER[access_status(row)])
    if not users:
        return "Tutor · пользователей пока нет."
    pages = (len(users) + PAGE_SIZE - 1) // PAGE_SIZE
    if page > pages:
        return f"В Tutor {pages} стр. Начни с 1."
    statuses = [access_status(row) for row in users]
    title = f"Tutor · {'статистика' if action == 'stats' else 'доступ'} · {page}/{pages}"
    summary = (f"Авторизованы: {statuses.count('approved')} · "
               f"ожидают: {statuses.count('pending')} · забанены: {statuses.count('blocked')}")
    result = [title + "\n" + summary]
    for row in users[(page - 1) * PAGE_SIZE:page * PAGE_SIZE]:
        text = describe_guest(row)
        if action == "stats":
            text += "\n" + profile_stats(directory / f"{row['id']}.sqlite3", row["id"])
        result.append(text)
    if action == "users":
        prefix = "/tutor " if external else "/"
        result.append(f"Доступ: {prefix}ban ID · {prefix}unban ID · {prefix}approve ID")
    if page < pages:
        command = "/stats" if action == "stats" else "/users"
        if external:
            command = "/tutor_stats page" if action == "stats" else "/tutor users"
        result.append(f"Дальше: {command} {page + 1}")
    return "\n\n".join(result)
