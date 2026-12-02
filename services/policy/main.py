"""argos-policy: policy decision point.

Every agent or human action is checked here before it happens. Decisions are
recorded with the hash of their inputs so an auditor can replay them.
"""

from __future__ import annotations

import json
import os
from contextlib import asynccontextmanager
from datetime import UTC, datetime
from pathlib import Path
from typing import Annotated, Any

from fastapi import Depends, FastAPI, HTTPException, Query, status
from pydantic import BaseModel, Field

from argos_core.auth import Principal, require
from argos_core.db import Database, execute_script
from argos_core.hashing import inputs_hash
from argos_core.ids import new_id
from services.policy.engine import Policy, PolicySyntaxError, decide, load_policies

SCHEMA = """
CREATE TABLE IF NOT EXISTS decisions (
    id             TEXT PRIMARY KEY,
    created_at     TEXT NOT NULL,
    principal_id   TEXT NOT NULL,
    principal_role TEXT NOT NULL,
    action         TEXT NOT NULL,
    resource       TEXT NOT NULL,
    context        TEXT NOT NULL,
    inputs_hash    TEXT NOT NULL,
    decision       TEXT NOT NULL CHECK (decision IN ('allow','deny')),
    matched        TEXT NOT NULL,
    reasons        TEXT NOT NULL,
    run_id         TEXT
);
CREATE INDEX IF NOT EXISTS decisions_run_idx ON decisions(run_id);
"""

POLICY_DIR = os.environ.get("ARGOS_POLICY_DIR", "services/policy/policies")
db = Database.from_env("ARGOS_POLICY_DB", "data/policy.db")


def init_db(database: Database) -> None:
    with database.tx() as conn:
        execute_script(conn, SCHEMA)


@asynccontextmanager
async def lifespan(_: FastAPI):
    init_db(db)
    yield


app = FastAPI(title="argos-policy", version="0.1.0", lifespan=lifespan)
AuthDep = Annotated[Principal, Depends(require())]

_policies: list[Policy] | None = None


def policies() -> list[Policy]:
    global _policies
    if _policies is None:
        try:
            _policies = load_policies(Path(POLICY_DIR))
        except PolicySyntaxError as exc:  # fail closed
            raise HTTPException(
                status.HTTP_503_SERVICE_UNAVAILABLE, f"policy load failed: {exc}"
            ) from exc
    return _policies


class DecisionRequest(BaseModel):
    action: str = Field(min_length=3, max_length=80)
    resource: dict[str, Any] = Field(default_factory=dict)
    context: dict[str, Any] = Field(default_factory=dict)
    run_id: str | None = None


@app.get("/health")
def health() -> dict[str, Any]:
    return {"status": "ok", "service": "argos-policy", "policies": len(policies())}


@app.get("/policies")
def list_policies(_: AuthDep) -> list[dict[str, str]]:
    return [{"id": p.policy_id, "effect": p.effect} for p in policies()]


@app.post("/decision")
def make_decision(request: DecisionRequest, principal: AuthDep) -> dict[str, Any]:
    """Decide on the caller's action. The role always comes from the token."""
    actor = {"id": principal.sub, "role": principal.role}
    payload = {
        "principal": actor,
        "action": request.action,
        "resource": request.resource,
        "context": request.context,
    }
    try:
        outcome = decide(policies(), payload)
    except PolicySyntaxError as exc:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, str(exc)) from exc

    record = {
        "id": new_id("pol"),
        "created_at": datetime.now(UTC).isoformat(),
        "principal_id": principal.sub,
        "principal_role": principal.role,
        "action": request.action,
        "resource": request.resource,
        "context": request.context,
        "inputs_hash": inputs_hash(payload),
        "decision": outcome.decision,
        "matched": outcome.matched,
        "reasons": outcome.reasons,
        "run_id": request.run_id,
    }
    db.execute(
        "INSERT INTO decisions (id, created_at, principal_id, principal_role, action, resource,"
        " context, inputs_hash, decision, matched, reasons, run_id)"
        " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (
            record["id"],
            record["created_at"],
            record["principal_id"],
            record["principal_role"],
            record["action"],
            json.dumps(record["resource"], sort_keys=True),
            json.dumps(record["context"], sort_keys=True),
            record["inputs_hash"],
            record["decision"],
            json.dumps(record["matched"]),
            json.dumps(record["reasons"]),
            record["run_id"],
        ),
    )
    return record


@app.get("/decisions")
def list_decisions(
    _: AuthDep,
    run_id: Annotated[str | None, Query()] = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 100,
) -> list[dict[str, Any]]:
    if run_id:
        rows = db.query(
            "SELECT * FROM decisions WHERE run_id = ? ORDER BY created_at LIMIT ?", (run_id, limit)
        )
    else:
        rows = db.query("SELECT * FROM decisions ORDER BY created_at DESC LIMIT ?", (limit,))
    return [
        {
            **dict(row),
            "resource": json.loads(row["resource"]),
            "context": json.loads(row["context"]),
            "matched": json.loads(row["matched"]),
            "reasons": json.loads(row["reasons"]),
        }
        for row in rows
    ]
