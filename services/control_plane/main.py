"""argos-control-plane: the kill switch.

Three modes, persisted so a restart cannot silently unfreeze:

  normal  - the agent may act
  watch   - the agent may act; every decision is flagged for review
  freeze  - the agent may take no new action and no payment may be posted

The backend and policy checks read this state before every action and treat an
unreachable control plane as ``freeze`` (fail closed).
"""

from __future__ import annotations

from contextlib import asynccontextmanager
from datetime import UTC, datetime
from typing import Annotated, Any, Literal

from fastapi import Depends, FastAPI, HTTPException, status
from pydantic import BaseModel, Field

from argos_core.auth import Principal, require
from argos_core.db import Database, execute_script
from argos_core.ids import new_id

Mode = Literal["normal", "watch", "freeze"]

SCHEMA = """
CREATE TABLE IF NOT EXISTS control_state (
    id         INTEGER PRIMARY KEY CHECK (id = 1),
    mode       TEXT NOT NULL CHECK (mode IN ('normal','watch','freeze')),
    reason     TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    updated_by TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS control_events (
    id         TEXT PRIMARY KEY,
    created_at TEXT NOT NULL,
    mode       TEXT NOT NULL,
    reason     TEXT NOT NULL,
    actor_id   TEXT NOT NULL,
    actor_role TEXT NOT NULL
);
"""

db = Database.from_env("ARGOS_CONTROL_DB", "data/control.db")


def init_db(database: Database) -> None:
    with database.tx() as conn:
        execute_script(conn, SCHEMA)
        conn.execute(
            "INSERT OR IGNORE INTO control_state (id, mode, reason, updated_at, updated_by)"
            " VALUES (1, 'normal', 'initial state', ?, 'system')",
            (datetime.now(UTC).isoformat(),),
        )


@asynccontextmanager
async def lifespan(_: FastAPI):
    init_db(db)
    yield


app = FastAPI(title="argos-control-plane", version="0.1.0", lifespan=lifespan)
AdminDep = Annotated[Principal, Depends(require("admin"))]
ReaderDep = Annotated[Principal, Depends(require())]


class StateRequest(BaseModel):
    mode: Mode
    reason: str = Field(min_length=3, max_length=300)


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok", "service": "argos-control-plane"}


@app.get("/state")
def get_state(_: ReaderDep) -> dict[str, Any]:
    row = db.one("SELECT * FROM control_state WHERE id = 1")
    if row is None:
        # Fail closed: unknown state is treated as frozen.
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "control state missing")
    return dict(row)


@app.post("/state")
def set_state(request: StateRequest, principal: AdminDep) -> dict[str, Any]:
    now = datetime.now(UTC).isoformat()
    with db.tx() as conn:
        conn.execute(
            "UPDATE control_state SET mode = ?, reason = ?, updated_at = ?, updated_by = ?"
            " WHERE id = 1",
            (request.mode, request.reason, now, principal.sub),
        )
        conn.execute(
            "INSERT INTO control_events (id, created_at, mode, reason, actor_id, actor_role)"
            " VALUES (?, ?, ?, ?, ?, ?)",
            (new_id("ctl"), now, request.mode, request.reason, principal.sub, principal.role),
        )
    row = db.one("SELECT * FROM control_state WHERE id = 1")
    assert row is not None
    return dict(row)


@app.get("/events")
def list_events(_: AdminDep, limit: int = 50) -> list[dict[str, Any]]:
    return [
        dict(row)
        for row in db.query(
            "SELECT * FROM control_events ORDER BY created_at DESC LIMIT ?", (limit,)
        )
    ]
