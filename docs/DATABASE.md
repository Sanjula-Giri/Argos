# Data model

## 1. Ownership

Phase 0 uses **one SQLite database file per service**. No service reads
another's file; cross-service facts travel over HTTP. This keeps the skeleton
runnable with no infrastructure and forces the boundaries that Phase 1 will
keep when the files become Postgres schemas.

| Service | File (default) | Env var |
| --- | --- | --- |
| backend | `data/backend.db` | `ARGOS_BACKEND_DB` |
| ledger | `data/ledger.db` | `ARGOS_LEDGER_DB` |
| policy | `data/policy.db` | `ARGOS_POLICY_DB` |
| audit | `data/audit.db` | `ARGOS_AUDIT_DB` |
| control | `data/control.db` | `ARGOS_CONTROL_DB` |

SQLite runs in WAL mode. Schema creation is idempotent and executed at service
startup; DDL containing triggers is applied with a splitter that understands
`BEGIN … END;`.

## 2. Backend

```
vendors(id PK, name, aliases, expense_account, bank_account, created_at)
runs(id PK, created_at, updated_at, status, filename, trace_id,
     invoice JSON, proposal JSON, vendor_id, ledger_txn_id, error)
run_steps(run_id FK, seq, node, status, detail, created_at, duration_ms,
          PK(run_id, seq))
approvals(id PK, run_id FK, approver_id, created_at)   -- unique(run_id, approver_id)
decisions(id PK, run_id, action, decision, policy_ids JSON, reasons JSON,
          inputs_hash, created_at)
```

- `runs.status ∈ {proposed, needs_review, posted, rejected, frozen, failed}`.
- `runs.invoice` / `proposal` are JSON blobs: what the agent read and what it
  proposed are preserved verbatim for replay and audit.
- `approvals` is the two-approver mechanism. The count is
  `COUNT(DISTINCT approver_id)`; the primary uniqueness makes a repeated
  approval from the same user a no-op.
- `run_steps` is the visible reasoning trail; `seq` orders the graph nodes.
- Vendors start empty and are seeded from `infra/data/vendors.csv` by
  `services/data_loader` (idempotent). `banks_account` is never derived from an
  invoice.

## 3. Ledger

```
accounts(code PK, name, type)          -- asset | liability | expense | ...
txns(id PK, description, currency, run_id, idempotency_key UNIQUE, created_at)
postings(txn_id FK, account FK, debit_cents, credit_cents, memo)
```

Seed accounts: `1000` Cash, `2000` Accounts payable, `6100` Software expense,
`6200` Office supplies, `6300` Professional services.

Invariants enforced in the service:

1. At least two lines; each line carries exactly one of debit/credit.
2. `SUM(debit_cents) = SUM(credit_cents)` per transaction.
3. Every account exists.
4. `idempotency_key` is unique; a retry returns the original transaction.
5. `txns` and `postings` reject UPDATE and DELETE via triggers.

Money is integer cents (`INTEGER NOT NULL`), never a float. Balances are
derived from postings, not stored, so they cannot drift.

## 4. Policy

```
decisions(id PK, action, decision, matched JSON, reasons JSON,
          inputs_hash, run_id, principal_id, created_at)
```

Every request is recorded with a hash of the canonical inputs, so an auditor
can replay the same decision against the same policy version. Policies
themselves are files (`services/policy/policies/*.policy`), not rows: a policy
change is a reviewed commit, not a database edit. Phase 4 adds versioned policy
bundles and a signed digest per decision.

## 5. Audit

```
records(seq PK, id UNIQUE, created_at, actor_id, actor_role, action,
        resource JSON, decision, run_id, trace_id, payload JSON,
        prev_hash, hash)
```

`hash = SHA-256(canonical_json(record_without_hash) + prev_hash)`. `seq` starts
at 1 and `prev_hash` is the previous record's `hash` (64 zeros for the first).
`/verify` recomputes the chain and reports the first mismatch.

Triggers abort UPDATE and DELETE. A second copy is appended as NDJSON to
`ARGOS_WORM_DIR` (one line per record, flushed) to stand in for an object-lock
bucket. Phase 1 moves the mirror to MinIO with retention and replication;
the database remains the queryable index.

## 6. Control plane

```
control_state(id=1, mode, reason, updated_at, updated_by)
control_events(id PK, from_mode, to_mode, reason, actor_id, created_at)
```

`mode ∈ {normal, watch, freeze}`. The single row is persisted so a restart
cannot unfreeze the system. Every change appends an event with the actor and
reason.

## 7. Transactions and failure

SQLite gives each service local atomicity. Cross-service operations (approval →
ledger → audit) are **not** one transaction. The design compensates:

- the ledger post is idempotent per run;
- the run is marked `posted` only after the ledger confirms;
- audit failure prevents the success state and surfaces 503;
- a reconciler (Phase 1 outbox) will compare posted runs to ledger transactions
  and audit records.

This is a deliberate Phase 0 trade-off, listed in `ARCHITECTURE.md`.

## 8. Migration to Postgres (Phase 1)

1. One schema per service, one role per service, no cross-schema grants.
2. Alembic per service; DDL translated (JSONB for blobs, `BIGSERIAL` for audit
   `seq`, `CHECK` constraints preserved, triggers replaced by privileges and
   revoke-based append-only enforcement).
3. `NUMERIC(14,0)` or `BIGINT` for cents; never `MONEY`.
4. Outbox table in the backend, consumed by a ledger poster with retries and a
   reconciliation job.
5. Backfill from SQLite with a verified row count and a chain re-verification
   after import.
6. Contract tests run against both backends before cutover.

## 9. Retention

- Runs, approvals, decisions and ledger rows: retained for the accounting
  retention period (7 years typical), never edited.
- Audit records: retained at least as long, mirrored off-box.
- Uploaded invoice text: stored inside `runs.invoice` in Phase 0; Phase 1 moves
  the original document to object storage with a hash reference and applies
  retention/PII policy.
