"""`users` table in the D SQLite DB (D6). Holds nothing about a person except the nickname."""
import os
import sqlite3
from datetime import datetime
from typing import Optional

SCHEMA = """
CREATE TABLE IF NOT EXISTS users(
  user_id INTEGER PRIMARY KEY,
  provider TEXT NOT NULL,
  provider_user_id TEXT NOT NULL,
  nickname TEXT,
  created_at TEXT NOT NULL,
  last_login_at TEXT NOT NULL,
  UNIQUE(provider, provider_user_id)
)
"""

# Columns exported to backups/users.csv (D10). No tokens or secrets exist in this table.
CSV_COLUMNS = ("user_id", "provider", "provider_user_id", "nickname", "created_at", "last_login_at")


def _now() -> str:
    return datetime.now().isoformat(timespec="seconds")


def connect(path: str) -> sqlite3.Connection:
    parent = os.path.dirname(os.path.abspath(path))
    os.makedirs(parent, exist_ok=True)
    con = sqlite3.connect(path)
    con.row_factory = sqlite3.Row
    con.execute(SCHEMA)
    return con


def login(path: str, provider: str, provider_user_id: str, nickname: str) -> int:
    """Find-or-create; refreshes nickname and last_login_at. Returns user_id."""
    now = _now()
    con = connect(path)
    try:
        with con:
            con.execute(
                "INSERT INTO users(provider, provider_user_id, nickname, created_at, last_login_at) "
                "VALUES(?,?,?,?,?) ON CONFLICT(provider, provider_user_id) "
                "DO UPDATE SET nickname=excluded.nickname, last_login_at=excluded.last_login_at",
                (provider, provider_user_id, nickname, now, now))
            row = con.execute("SELECT user_id FROM users WHERE provider=? AND provider_user_id=?",
                              (provider, provider_user_id)).fetchone()
        return int(row["user_id"])
    finally:
        con.close()


def get(path: str, user_id: int) -> Optional[dict]:
    if not os.path.exists(path):
        return None
    con = connect(path)
    try:
        row = con.execute("SELECT * FROM users WHERE user_id=?", (user_id,)).fetchone()
        return dict(row) if row else None
    finally:
        con.close()
