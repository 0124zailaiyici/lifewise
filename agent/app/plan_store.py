import json
import sqlite3
import threading
import time
import uuid
from pathlib import Path

DB_PATH = Path(__file__).resolve().parents[1] / "data" / "plans.sqlite"
_LOCK = threading.Lock()
_CONN = sqlite3.connect(str(DB_PATH), check_same_thread=False)
_CONN.execute(
    """
    CREATE TABLE IF NOT EXISTS plans (
        plan_id TEXT PRIMARY KEY,
        user_id INTEGER NOT NULL,
        payload TEXT NOT NULL,
        saved INTEGER NOT NULL DEFAULT 0,
        created_at REAL NOT NULL
    )
    """
)
_CONN.commit()


def save_draft(user_id: int, payload: dict) -> str:
    plan_id = uuid.uuid4().hex
    with _LOCK:
        _CONN.execute(
            "INSERT INTO plans(plan_id, user_id, payload, created_at) VALUES (?, ?, ?, ?)",
            (plan_id, user_id, json.dumps(payload, ensure_ascii=False), time.time()),
        )
        _CONN.commit()
    return plan_id


def get_plan(plan_id: str, user_id: int) -> tuple[dict, bool] | None:
    row = _CONN.execute(
        "SELECT payload, saved FROM plans WHERE plan_id = ? AND user_id = ?",
        (plan_id, user_id),
    ).fetchone()
    if not row:
        return None
    return json.loads(row[0]), bool(row[1])


def mark_saved(plan_id: str) -> None:
    with _LOCK:
        _CONN.execute("UPDATE plans SET saved = 1 WHERE plan_id = ?", (plan_id,))
        _CONN.commit()
