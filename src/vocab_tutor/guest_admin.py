"""Private learner registry, access control and durable notification queues."""

from __future__ import annotations

import re
import sqlite3
from datetime import datetime, time, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

SCHEMA = """
CREATE TABLE IF NOT EXISTS guests (
    id INTEGER PRIMARY KEY,
    display_name TEXT NOT NULL DEFAULT '',
    username TEXT NOT NULL DEFAULT '',
    joined_at TEXT,
    last_seen TEXT,
    banned INTEGER NOT NULL DEFAULT 0,
    approved INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS guest_activity (
    user_id INTEGER NOT NULL,
    report_date TEXT NOT NULL,
    PRIMARY KEY (user_id, report_date)
);
CREATE TABLE IF NOT EXISTS notices (
    key TEXT PRIMARY KEY,
    body TEXT NOT NULL,
    ban_user INTEGER,
    sent_at TEXT
);
CREATE TABLE IF NOT EXISTS approval_notices (
    user_id INTEGER PRIMARY KEY,
    queued_at TEXT NOT NULL
);
"""


AMSTERDAM = ZoneInfo("Europe/Amsterdam")
ACCESS_LABELS = {"pending": "ожидает одобрения", "approved": "доступ открыт", "blocked": "заблокирован"}
ACCESS_ACTIONS = {
    "pending": (("approve", "Авторизовать"), ("ban", "Забанить")),
    "approved": (("ban", "Забанить"),),
    "blocked": (("unban", "Разбанить"),),
}


def reporting_window(now=None):
    now = (now or datetime.now(AMSTERDAM)).astimezone(AMSTERDAM)
    monday = now.date() - timedelta(days=now.weekday())
    end = datetime.combine(monday, time(9), AMSTERDAM)
    if now < end:
        end -= timedelta(days=7)
    return end - timedelta(days=7), end


def utc_now():
    return datetime.now(timezone.utc).isoformat()


def display_label(row):
    name = row["display_name"] or "Пользователь"
    username = f" (@{row['username']})" if row["username"] else ""
    return f"{name}{username} · ID {row['id']}"


def access_status(row):
    if row["banned"]:
        return "blocked"
    return "approved" if row["approved"] else "pending"


def access_card(row):
    status = access_status(row)
    return {
        "text": f"Tutor · {ACCESS_LABELS[status]}\n{display_label(row)}",
        "buttons": [
            {"text": label, "callback_data": f"tutor-access:{action}:{row['id']}"}
            for action, label in ACCESS_ACTIONS[status]
        ],
    }


class GuestAdmin:
    def __init__(self, path: Path):
        self.conn = sqlite3.connect(path)
        self.conn.row_factory = sqlite3.Row
        try:
            self.conn.executescript(SCHEMA)
            self.conn.execute("BEGIN IMMEDIATE")
            columns = {row["name"] for row in self.conn.execute("PRAGMA table_info(guests)")}
            if "approved" not in columns:
                self.conn.execute("ALTER TABLE guests ADD COLUMN approved INTEGER NOT NULL DEFAULT 0")
            self.conn.commit()
        except Exception:
            self.conn.close()
            raise

    def close(self):
        self.conn.close()

    def import_existing(self, directory: Path):
        with self.conn:
            for file in directory.glob("*.sqlite3"):
                if file.stem.isascii() and file.stem.isdecimal():
                    self.conn.execute("INSERT OR IGNORE INTO guests(id) VALUES (?)", (int(file.stem),))

    def get(self, user_id: int):
        return self.conn.execute("SELECT * FROM guests WHERE id = ?", (user_id,)).fetchone()

    def observe(self, user_id: int, name: str, username: str | None):
        now = utc_now()
        name = " ".join("".join(c for c in name if c.isprintable()).split())[:100]
        username = username if username and re.fullmatch(r"[A-Za-z0-9_]{1,32}", username) else ""
        with self.conn:
            self.conn.execute(
                """INSERT INTO guests(id,display_name,username,joined_at,last_seen)
                   VALUES (?,?,?,?,?) ON CONFLICT(id) DO UPDATE SET
                   display_name=excluded.display_name, username=excluded.username,
                   joined_at=COALESCE(guests.joined_at, excluded.joined_at), last_seen=excluded.last_seen""",
                (user_id, name, username, now, now),
            )
            _, previous_end = reporting_window(datetime.fromisoformat(now))
            report_date = (previous_end.date() + timedelta(days=7)).isoformat()
            self.conn.execute(
                "INSERT OR IGNORE INTO guest_activity VALUES (?, ?)", (user_id, report_date),
            )
            row = self.get(user_id)
            if access_status(row) == "pending":
                self.conn.execute(
                    "INSERT OR IGNORE INTO notices(key,body,ban_user) VALUES (?,?,?)",
                    (f"guest:{user_id}", access_card(row)["text"], user_id),
                )
            return row

    def set_access(self, user_id: int, action: str):
        changes = {
            "approve": "approved=1 WHERE id=? AND banned=0 AND approved=0",
            "ban": "banned=1 WHERE id=?",
            "unban": "banned=0 WHERE id=?",
        }
        with self.conn:
            updated = self.conn.execute(f"UPDATE guests SET {changes[action]}", (user_id,))
            if action == "approve" and updated.rowcount:
                self.conn.execute("INSERT INTO approval_notices VALUES (?, ?)", (user_id, utc_now()))
            return self.get(user_id)
