"""Storage for the Argos agent service: runs, steps, vendors and approvals."""

from __future__ import annotations

import os

from argos_core.db import Database, execute_script

SCHEMA = """
CREATE TABLE IF NOT EXISTS vendors (
    id              TEXT PRIMARY KEY,
    name            TEXT NOT NULL,
    aliases         TEXT NOT NULL DEFAULT '',
    expense_account TEXT NOT NULL DEFAULT '6100',
    bank_account    TEXT NOT NULL DEFAULT '',
    created_at      TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS runs (
    id           TEXT PRIMARY KEY,
    created_at   TEXT NOT NULL,
    updated_at   TEXT NOT NULL,
    status       TEXT NOT NULL CHECK (
        status IN ('proposed','needs_review','posted','rejected','frozen','failed')
    ),
    filename     TEXT NOT NULL,
    trace_id     TEXT NOT NULL,
    invoice      TEXT NOT NULL,
    proposal     TEXT,
    vendor_id    TEXT,
    ledger_txn_id TEXT,
    error        TEXT
);
CREATE TABLE IF NOT EXISTS run_steps (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    run_id     TEXT NOT NULL REFERENCES runs(id),
    seq        INTEGER NOT NULL,
    node       TEXT NOT NULL,
    status     TEXT NOT NULL,
    detail     TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL,
    duration_ms INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS approvals (
    id          TEXT PRIMARY KEY,
    run_id      TEXT NOT NULL REFERENCES runs(id),
    approver_id TEXT NOT NULL,
    created_at  TEXT NOT NULL,
    UNIQUE (run_id, approver_id)
);
CREATE TABLE IF NOT EXISTS decisions (
    id          TEXT PRIMARY KEY,
    run_id      TEXT NOT NULL,
    action      TEXT NOT NULL,
    decision    TEXT NOT NULL,
    policy_ids  TEXT NOT NULL,
    reasons     TEXT NOT NULL,
    inputs_hash TEXT NOT NULL,
    created_at  TEXT NOT NULL
);
"""

SEED_VENDORS = [
    ("vnd_northwind", "Northwind Traders", "northwind", "6200"),
    ("vnd_contoso", "Contoso Cloud Services", "contoso,contoso cloud", "6100"),
    ("vnd_fabrikam", "Fabrikam Consulting", "fabrikam", "6300"),
]


def init_db(database: Database) -> None:
    with database.tx() as conn:
        execute_script(conn, SCHEMA)
        from datetime import UTC, datetime

        now = datetime.now(UTC).isoformat()
        for vendor_id, name, aliases, account in SEED_VENDORS:
            conn.execute(
                "INSERT OR IGNORE INTO vendors (id, name, aliases, expense_account, bank_account,"
                " created_at) VALUES (?, ?, ?, ?, '', ?)",
                (vendor_id, name, aliases, account, now),
            )


db = Database.from_env("ARGOS_BACKEND_DB", os.environ.get("ARGOS_DATA_DIR", "data") + "/backend.db")
