"""SQLite persistence for Agent runs, events, preferences, and itineraries."""
from __future__ import annotations

import json
import sqlite3
from contextlib import contextmanager
from datetime import date, datetime
from typing import Any

from app.config import BUSINESS_DATABASE_PATH


TERMINAL_STATUSES = {"completed", "failed", "cancelled"}
WAITING_STATUSES = {"waiting_input", "waiting_approval"}


def _json_default(value: Any):
    if isinstance(value, (date, datetime)):
        return value.isoformat()
    if hasattr(value, "model_dump"):
        return value.model_dump(mode="json")
    if hasattr(value, "value"):
        return value.value
    return str(value)


def dumps(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, default=_json_default)


def loads(value: str | None, default: Any = None):
    if value in (None, ""):
        return default
    return json.loads(value)


def get_connection() -> sqlite3.Connection:
    BUSINESS_DATABASE_PATH.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(BUSINESS_DATABASE_PATH, timeout=30)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys=ON")
    connection.execute("PRAGMA journal_mode=WAL")
    connection.execute("PRAGMA busy_timeout=30000")
    return connection


@contextmanager
def connection_scope():
    connection = get_connection()
    try:
        yield connection
        connection.commit()
    except Exception:
        connection.rollback()
        raise
    finally:
        connection.close()


def init_agent_database() -> None:
    with connection_scope() as connection:
        connection.executescript(
            """
            CREATE TABLE IF NOT EXISTS user_preferences (
                user_id TEXT PRIMARY KEY,
                preferences_json TEXT NOT NULL DEFAULT '{}',
                updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            );

            CREATE TABLE IF NOT EXISTS agent_runs (
                thread_id TEXT PRIMARY KEY,
                user_id TEXT NOT NULL,
                original_request TEXT NOT NULL,
                status TEXT NOT NULL,
                current_stage TEXT NOT NULL,
                input_json TEXT NOT NULL,
                state_json TEXT,
                interrupt_json TEXT,
                error_json TEXT,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                completed_at TEXT
            );

            CREATE INDEX IF NOT EXISTS idx_agent_runs_user_updated
            ON agent_runs(user_id, updated_at DESC);

            CREATE TABLE IF NOT EXISTS agent_events (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                thread_id TEXT NOT NULL,
                event_type TEXT NOT NULL,
                stage TEXT NOT NULL,
                payload_json TEXT NOT NULL DEFAULT '{}',
                dedupe_key TEXT,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY(thread_id) REFERENCES agent_runs(thread_id) ON DELETE CASCADE,
                UNIQUE(thread_id, dedupe_key)
            );

            CREATE INDEX IF NOT EXISTS idx_agent_events_thread_id
            ON agent_events(thread_id, id);

            CREATE TABLE IF NOT EXISTS agent_itineraries (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                thread_id TEXT NOT NULL UNIQUE,
                user_id TEXT NOT NULL,
                itinerary_json TEXT NOT NULL,
                validation_json TEXT,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY(thread_id) REFERENCES agent_runs(thread_id) ON DELETE CASCADE
            );
            """
        )


def create_run(thread_id: str, user_id: str, payload: dict[str, Any]) -> None:
    with connection_scope() as connection:
        connection.execute(
            """
            INSERT INTO agent_runs (
                thread_id, user_id, original_request, status, current_stage, input_json
            ) VALUES (?, ?, ?, 'queued', 'queued', ?)
            """,
            (thread_id, user_id, payload["original_request"], dumps(payload)),
        )


def _row_to_run(row: sqlite3.Row) -> dict[str, Any]:
    result = dict(row)
    for key in ("input_json", "state_json", "interrupt_json", "error_json"):
        result[key.removesuffix("_json")] = loads(result.pop(key), None)
    return result


def get_run(thread_id: str, user_id: str | None = None) -> dict[str, Any] | None:
    with connection_scope() as connection:
        if user_id is None:
            row = connection.execute(
                "SELECT * FROM agent_runs WHERE thread_id=?", (thread_id,)
            ).fetchone()
        else:
            row = connection.execute(
                "SELECT * FROM agent_runs WHERE thread_id=? AND user_id=?",
                (thread_id, user_id),
            ).fetchone()
    return _row_to_run(row) if row else None


def list_runs(user_id: str, limit: int = 50) -> list[dict[str, Any]]:
    with connection_scope() as connection:
        rows = connection.execute(
            """
            SELECT * FROM agent_runs
            WHERE user_id=?
            ORDER BY updated_at DESC
            LIMIT ?
            """,
            (user_id, limit),
        ).fetchall()
    return [_row_to_run(row) for row in rows]


def list_recoverable_runs() -> list[dict[str, Any]]:
    with connection_scope() as connection:
        rows = connection.execute(
            """
            SELECT * FROM agent_runs
            WHERE status IN ('queued', 'running')
            ORDER BY created_at ASC
            """
        ).fetchall()
    return [_row_to_run(row) for row in rows]


def update_run(
    thread_id: str,
    *,
    status: str | None = None,
    current_stage: str | None = None,
    state: dict[str, Any] | None = None,
    interrupt: Any | None = None,
    error: Any | None = None,
) -> None:
    assignments = ["updated_at=CURRENT_TIMESTAMP"]
    values: list[Any] = []
    if status is not None:
        assignments.append("status=?")
        values.append(status)
        if status == "completed":
            assignments.append("completed_at=CURRENT_TIMESTAMP")
    if current_stage is not None:
        assignments.append("current_stage=?")
        values.append(current_stage)
    if state is not None:
        assignments.append("state_json=?")
        values.append(dumps(state))
    if interrupt is not None:
        assignments.append("interrupt_json=?")
        values.append(dumps(interrupt))
    elif status in {"running", "completed"}:
        assignments.append("interrupt_json=NULL")
    if error is not None:
        assignments.append("error_json=?")
        values.append(dumps(error))
    values.append(thread_id)
    with connection_scope() as connection:
        connection.execute(
            f"UPDATE agent_runs SET {', '.join(assignments)} WHERE thread_id=?", values
        )


def append_event(
    thread_id: str,
    event_type: str,
    stage: str,
    payload: dict[str, Any] | None = None,
    dedupe_key: str | None = None,
) -> int | None:
    with connection_scope() as connection:
        cursor = connection.execute(
            """
            INSERT OR IGNORE INTO agent_events (
                thread_id, event_type, stage, payload_json, dedupe_key
            ) VALUES (?, ?, ?, ?, ?)
            """,
            (thread_id, event_type, stage, dumps(payload or {}), dedupe_key),
        )
        return cursor.lastrowid if cursor.rowcount else None


def list_events(thread_id: str, user_id: str, after_id: int = 0) -> list[dict[str, Any]]:
    if get_run(thread_id, user_id) is None:
        return []
    with connection_scope() as connection:
        rows = connection.execute(
            """
            SELECT id, event_type, stage, payload_json, created_at
            FROM agent_events
            WHERE thread_id=? AND id>?
            ORDER BY id ASC
            """,
            (thread_id, after_id),
        ).fetchall()
    return [
        {
            "id": row["id"],
            "event_type": row["event_type"],
            "stage": row["stage"],
            "payload": loads(row["payload_json"], {}),
            "created_at": row["created_at"],
        }
        for row in rows
    ]


def get_user_preferences(user_id: str) -> dict[str, Any]:
    with connection_scope() as connection:
        row = connection.execute(
            "SELECT preferences_json FROM user_preferences WHERE user_id=?", (user_id,)
        ).fetchone()
    return loads(row["preferences_json"], {}) if row else {}


def set_user_preferences(user_id: str, preferences: dict[str, Any]) -> None:
    with connection_scope() as connection:
        connection.execute(
            """
            INSERT INTO user_preferences(user_id, preferences_json, updated_at)
            VALUES (?, ?, CURRENT_TIMESTAMP)
            ON CONFLICT(user_id) DO UPDATE SET
                preferences_json=excluded.preferences_json,
                updated_at=CURRENT_TIMESTAMP
            """,
            (user_id, dumps(preferences)),
        )


def save_itinerary_idempotent(
    thread_id: str,
    user_id: str,
    itinerary: dict[str, Any],
    validation: dict[str, Any] | None,
) -> int:
    with connection_scope() as connection:
        connection.execute(
            """
            INSERT INTO agent_itineraries (
                thread_id, user_id, itinerary_json, validation_json
            ) VALUES (?, ?, ?, ?)
            ON CONFLICT(thread_id) DO UPDATE SET
                itinerary_json=excluded.itinerary_json,
                validation_json=excluded.validation_json,
                updated_at=CURRENT_TIMESTAMP
            """,
            (thread_id, user_id, dumps(itinerary), dumps(validation) if validation else None),
        )
        row = connection.execute(
            "SELECT id FROM agent_itineraries WHERE thread_id=? AND user_id=?",
            (thread_id, user_id),
        ).fetchone()
    if row is None:
        raise PermissionError("无法保存不属于当前用户的行程")
    return int(row["id"])


def get_itinerary(thread_id: str, user_id: str) -> dict[str, Any] | None:
    with connection_scope() as connection:
        row = connection.execute(
            """
            SELECT id, itinerary_json, validation_json, created_at, updated_at
            FROM agent_itineraries
            WHERE thread_id=? AND user_id=?
            """,
            (thread_id, user_id),
        ).fetchone()
    if not row:
        return None
    return {
        "id": row["id"],
        "itinerary": loads(row["itinerary_json"], {}),
        "validation": loads(row["validation_json"], None),
        "created_at": row["created_at"],
        "updated_at": row["updated_at"],
    }

