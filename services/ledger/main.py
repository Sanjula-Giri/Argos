"""argos-ledger: append-only, double-entry ledger.

Rules enforced here, not in callers:
  * every transaction balances (sum of debits == sum of credits);
  * postings and transactions can never be updated or deleted (SQLite triggers);
  * posting a transaction requires the ``approver`` or ``admin`` role, so the
    agent can never write to the ledger itself;
  * ``idempotency_key`` makes an approval retry safe.
"""

from __future__ import annotations

import sqlite3
from contextlib import asynccontextmanager
from datetime import UTC, datetime
from typing import Annotated, Any

from fastapi import Depends, FastAPI, HTTPException, Query, status
from pydantic import BaseModel, Field

from argos_core.auth import Principal, require
from argos_core.db import Database, execute_script
from argos_core.ids import new_id

SCHEMA = """
CREATE TABLE IF NOT EXISTS accounts (
    code        TEXT PRIMARY KEY,
    name        TEXT NOT NULL,
    type        TEXT NOT NULL CHECK (type IN ('asset','liability','expense','revenue','equity'))
);
CREATE TABLE IF NOT EXISTS txns (
    id              TEXT PRIMARY KEY,
    idempotency_key TEXT NOT NULL UNIQUE,
    description     TEXT NOT NULL,
    currency        TEXT NOT NULL DEFAULT 'INR',
    run_id          TEXT,
    created_at      TEXT NOT NULL,
    created_by      TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS postings (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    txn_id       TEXT NOT NULL REFERENCES txns(id),
    account      TEXT NOT NULL REFERENCES accounts(code),
    debit_cents  INTEGER NOT NULL DEFAULT 0 CHECK (debit_cents >= 0),
    credit_cents INTEGER NOT NULL DEFAULT 0 CHECK (credit_cents >= 0),
    memo         TEXT NOT NULL DEFAULT '',
    CHECK ((debit_cents = 0) != (credit_cents = 0))
);
CREATE INDEX IF NOT EXISTS postings_account_idx ON postings(account);
CREATE TRIGGER IF NOT EXISTS postings_no_update BEFORE UPDATE ON postings
BEGIN SELECT RAISE(ABORT, 'ledger is append-only'); END;
CREATE TRIGGER IF NOT EXISTS postings_no_delete BEFORE DELETE ON postings
BEGIN SELECT RAISE(ABORT, 'ledger is append-only'); END;
CREATE TRIGGER IF NOT EXISTS txns_no_update BEFORE UPDATE ON txns
BEGIN SELECT RAISE(ABORT, 'ledger is append-only'); END;
CREATE TRIGGER IF NOT EXISTS txns_no_delete BEFORE DELETE ON txns
BEGIN SELECT RAISE(ABORT, 'ledger is append-only'); END;
"""

SEED_ACCOUNTS = [
    ("1000", "Cash", "asset"),
    ("2000", "Accounts payable", "liability"),
    ("6100", "Software expense", "expense"),
    ("6200", "Office supplies", "expense"),
    ("6300", "Professional services", "expense"),
]

db = Database.from_env("ARGOS_LEDGER_DB", "data/ledger.db")


def init_db(database: Database) -> None:
    with database.tx() as conn:
        execute_script(conn, SCHEMA)
        for code, name, kind in SEED_ACCOUNTS:
            conn.execute(
                "INSERT OR IGNORE INTO accounts (code, name, type) VALUES (?, ?, ?)",
                (code, name, kind),
            )


@asynccontextmanager
async def lifespan(_: FastAPI):
    init_db(db)
    yield


app = FastAPI(title="argos-ledger", version="0.1.0", lifespan=lifespan)
ApproverDep = Annotated[Principal, Depends(require("approver", "admin"))]
ReaderDep = Annotated[Principal, Depends(require())]


class Line(BaseModel):
    account: str = Field(min_length=1, max_length=32)
    debit_cents: int = Field(default=0, ge=0)
    credit_cents: int = Field(default=0, ge=0)
    memo: str = Field(default="", max_length=200)


class TxnRequest(BaseModel):
    idempotency_key: str = Field(min_length=1, max_length=120)
    description: str = Field(min_length=1, max_length=300)
    currency: str = Field(default="INR", min_length=3, max_length=3)
    run_id: str | None = None
    lines: list[Line] = Field(min_length=2)


def _serialise(txn: sqlite3.Row, postings: list[sqlite3.Row]) -> dict[str, Any]:
    return {
        "id": txn["id"],
        "idempotency_key": txn["idempotency_key"],
        "description": txn["description"],
        "currency": txn["currency"],
        "run_id": txn["run_id"],
        "created_at": txn["created_at"],
        "created_by": txn["created_by"],
        "postings": [dict(row) for row in postings],
    }


def _load(txn_id: str) -> dict[str, Any] | None:
    txn = db.one("SELECT * FROM txns WHERE id = ?", (txn_id,))
    if txn is None:
        return None
    postings = db.query("SELECT * FROM postings WHERE txn_id = ? ORDER BY id", (txn_id,))
    return _serialise(txn, postings)


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok", "service": "argos-ledger"}


@app.get("/accounts")
def list_accounts(_: ReaderDep) -> list[dict[str, Any]]:
    return [dict(row) for row in db.query("SELECT * FROM accounts ORDER BY code")]


@app.post("/txns", status_code=status.HTTP_201_CREATED)
def post_txn(request: TxnRequest, principal: ApproverDep) -> dict[str, Any]:
    debits = sum(line.debit_cents for line in request.lines)
    credits = sum(line.credit_cents for line in request.lines)
    if debits != credits or debits == 0:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_ENTITY,
            f"transaction does not balance: debits={debits} credits={credits}",
        )
    known = {row["code"] for row in db.query("SELECT code FROM accounts")}
    unknown = sorted({line.account for line in request.lines} - known)
    if unknown:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, f"unknown accounts: {unknown}")

    existing = db.one("SELECT id FROM txns WHERE idempotency_key = ?", (request.idempotency_key,))
    if existing is not None:
        replay = _load(existing["id"])
        assert replay is not None
        return replay

    txn_id = new_id("txn")
    created_at = datetime.now(UTC).isoformat()
    try:
        with db.tx() as conn:
            conn.execute(
                "INSERT INTO txns (id, idempotency_key, description, currency, run_id,"
                " created_at, created_by) VALUES (?, ?, ?, ?, ?, ?, ?)",
                (
                    txn_id,
                    request.idempotency_key,
                    request.description,
                    request.currency,
                    request.run_id,
                    created_at,
                    principal.sub,
                ),
            )
            conn.executemany(
                "INSERT INTO postings (txn_id, account, debit_cents, credit_cents, memo)"
                " VALUES (?, ?, ?, ?, ?)",
                [
                    (txn_id, line.account, line.debit_cents, line.credit_cents, line.memo)
                    for line in request.lines
                ],
            )
    except sqlite3.IntegrityError as exc:  # concurrent retry of the same key
        existing = db.one(
            "SELECT id FROM txns WHERE idempotency_key = ?", (request.idempotency_key,)
        )
        if existing is None:
            raise HTTPException(status.HTTP_409_CONFLICT, str(exc)) from exc
        replay = _load(existing["id"])
        assert replay is not None
        return replay

    stored = _load(txn_id)
    assert stored is not None
    return stored


@app.get("/txns")
def list_txns(
    _: ReaderDep, limit: Annotated[int, Query(ge=1, le=200)] = 50
) -> list[dict[str, Any]]:
    rows = db.query("SELECT id FROM txns ORDER BY created_at DESC LIMIT ?", (limit,))
    result = []
    for row in rows:
        item = _load(row["id"])
        if item is not None:
            result.append(item)
    return result


@app.get("/txns/{txn_id}")
def get_txn(txn_id: str, _: ReaderDep) -> dict[str, Any]:
    txn = _load(txn_id)
    if txn is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "transaction not found")
    return txn


@app.get("/trial-balance")
def trial_balance(_: ReaderDep) -> dict[str, Any]:
    rows = db.query(
        "SELECT a.code, a.name, a.type,"
        " COALESCE(SUM(p.debit_cents), 0) AS debits,"
        " COALESCE(SUM(p.credit_cents), 0) AS credits"
        " FROM accounts a LEFT JOIN postings p ON p.account = a.code"
        " GROUP BY a.code, a.name, a.type ORDER BY a.code"
    )
    accounts = [
        {
            "code": row["code"],
            "name": row["name"],
            "type": row["type"],
            "balance_cents": int(row["debits"]) - int(row["credits"]),
        }
        for row in rows
    ]
    total_debits = sum(item["balance_cents"] for item in accounts if item["balance_cents"] > 0)
    total_credits = -sum(item["balance_cents"] for item in accounts if item["balance_cents"] < 0)
    return {
        "accounts": accounts,
        "total_debits_cents": total_debits,
        "total_credits_cents": total_credits,
        "balanced": total_debits == total_credits,
    }
