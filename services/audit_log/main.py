"""argos-audit-log: append-only, hash-chained audit trail.

Every record's hash covers the previous record's hash, so altering or removing
a record breaks the chain and is reported by ``GET /verify``. The same record
is mirrored to an append-only NDJSON file that stands in for the MinIO WORM
bucket until Phase 1 wires the real bucket with object lock.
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
from argos_core.hashing import canonical_json, chain_hash, sha256_hex
from argos_core.ids import new_id

GENESIS = "0" * 64

SCHEMA = """
CREATE TABLE IF NOT EXISTS records (
    seq          INTEGER PRIMARY KEY AUTOINCREMENT,
    id           TEXT NOT NULL UNIQUE,
    created_at   TEXT NOT NULL,
    actor_id     TEXT NOT NULL,
    actor_role   TEXT NOT NULL,
    action       TEXT NOT NULL,
    resource     TEXT NOT NULL,
    decision     TEXT NOT NULL,
    run_id       TEXT,
    trace_id     TEXT,
    payload      TEXT NOT NULL,
    payload_hash TEXT NOT NULL,
    prev_hash    TEXT NOT NULL,
    hash         TEXT NOT NULL
);
CREATE TRIGGER IF NOT EXISTS records_no_update BEFORE UPDATE ON records
BEGIN SELECT RAISE(ABORT, 'audit log is append-only'); END;
CREATE TRIGGER IF NOT EXISTS records_no_delete BEFORE DELETE ON records
BEGIN SELECT RAISE(ABORT, 'audit log is append-only'); END;
"""

db = Database.from_env("ARGOS_AUDIT_DB", "data/audit.db")
WORM_DIR = Path(os.environ.get("ARGOS_WORM_DIR", "data/worm"))


def init_db(database: Database) -> None:
    with database.tx() as conn:
        execute_script(conn, SCHEMA)


def _mirror(record: dict[str, Any]) -> None:
    """Append-only mirror; opening per record with 'a' never overwrites."""
    WORM_DIR.mkdir(parents=True, exist_ok=True)
    path = WORM_DIR / "audit.ndjson"
    with path.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(record, sort_keys=True) + "\n")


@asynccontextmanager
async def lifespan(_: FastAPI):
    init_db(db)
    yield


app = FastAPI(title="argos-audit-log", version="0.1.0", lifespan=lifespan)
WriterDep = Annotated[Principal, Depends(require("service", "approver", "admin"))]
ReaderDep = Annotated[Principal, Depends(require("auditor", "service", "admin"))]


class AuditRequest(BaseModel):
    action: str = Field(min_length=3, max_length=120)
    resource: dict[str, Any] = Field(default_factory=dict)
    decision: str = Field(default="recorded", max_length=40)
    run_id: str | None = None
    trace_id: str | None = None
    payload: dict[str, Any] = Field(default_factory=dict)


def _row_to_dict(row: Any) -> dict[str, Any]:
    return {
        "seq": row["seq"],
        "id": row["id"],
        "created_at": row["created_at"],
        "actor": {"id": row["actor_id"], "role": row["actor_role"]},
        "action": row["action"],
        "resource": json.loads(row["resource"]),
        "decision": row["decision"],
        "run_id": row["run_id"],
        "trace_id": row["trace_id"],
        "payload": json.loads(row["payload"]),
        "payload_hash": row["payload_hash"],
        "prev_hash": row["prev_hash"],
        "hash": row["hash"],
    }


def _record_body(record: dict[str, Any]) -> dict[str, Any]:
    return {
        "seq": record["seq"],
        "id": record["id"],
        "created_at": record["created_at"],
        "actor": record["actor"],
        "action": record["action"],
        "resource": record["resource"],
        "decision": record["decision"],
        "run_id": record["run_id"],
        "trace_id": record["trace_id"],
        "payload_hash": record["payload_hash"],
        "prev_hash": record["prev_hash"],
    }


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok", "service": "argos-audit-log"}


@app.post("/records", status_code=status.HTTP_201_CREATED)
def append_record(request: AuditRequest, principal: WriterDep) -> dict[str, Any]:
    record_id = new_id("aud")
    created_at = datetime.now(UTC).isoformat()
    with db.tx() as conn:
        last = conn.execute("SELECT seq, hash FROM records ORDER BY seq DESC LIMIT 1").fetchone()
        seq = (last["seq"] + 1) if last else 1
        prev_hash = last["hash"] if last else GENESIS
        body = {
            "seq": seq,
            "id": record_id,
            "created_at": created_at,
            "actor": {"id": principal.sub, "role": principal.role},
            "action": request.action,
            "resource": request.resource,
            "decision": request.decision,
            "run_id": request.run_id,
            "trace_id": request.trace_id,
            "payload_hash": sha256_hex(canonical_json(request.payload)),
            "prev_hash": prev_hash,
        }
        digest = chain_hash(prev_hash, body)
        conn.execute(
            "INSERT INTO records (seq, id, created_at, actor_id, actor_role, action, resource,"
            " decision, run_id, trace_id, payload, payload_hash, prev_hash, hash)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                seq,
                record_id,
                created_at,
                principal.sub,
                principal.role,
                request.action,
                json.dumps(request.resource, sort_keys=True),
                request.decision,
                request.run_id,
                request.trace_id,
                json.dumps(request.payload, sort_keys=True),
                body["payload_hash"],
                prev_hash,
                digest,
            ),
        )
    record = dict(body)
    record["hash"] = digest
    _mirror(record)
    return record


@app.get("/records")
def list_records(
    _: ReaderDep,
    run_id: Annotated[str | None, Query()] = None,
    limit: Annotated[int, Query(ge=1, le=500)] = 200,
) -> list[dict[str, Any]]:
    if run_id:
        rows = db.query(
            "SELECT * FROM records WHERE run_id = ? ORDER BY seq LIMIT ?", (run_id, limit)
        )
    else:
        rows = db.query("SELECT * FROM records ORDER BY seq DESC LIMIT ?", (limit,))
    return [_row_to_dict(row) for row in rows]


@app.get("/records/{seq}")
def get_record(seq: int, _: ReaderDep) -> dict[str, Any]:
    row = db.one("SELECT * FROM records WHERE seq = ?", (seq,))
    if row is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "record not found")
    return _row_to_dict(row)


@app.get("/verify")
def verify(_: ReaderDep) -> dict[str, Any]:
    rows = db.query("SELECT * FROM records ORDER BY seq")
    expected_prev = GENESIS
    for row in rows:
        record = _row_to_dict(row)
        if record["prev_hash"] != expected_prev:
            return {
                "ok": False,
                "records": len(rows),
                "first_bad_seq": record["seq"],
                "reason": "previous hash mismatch",
            }
        if chain_hash(record["prev_hash"], _record_body(record)) != record["hash"]:
            return {
                "ok": False,
                "records": len(rows),
                "first_bad_seq": record["seq"],
                "reason": "record hash mismatch",
            }
        expected_prev = record["hash"]
    return {"ok": True, "records": len(rows), "first_bad_seq": None, "reason": None}
