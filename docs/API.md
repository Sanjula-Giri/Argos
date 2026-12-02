# API reference

All services speak JSON. Authentication is `Authorization: Bearer <JWT>` with
claims `sub`, `role`, `name`, `exp` (see `docs/SECURITY.md`). Errors use
FastAPI's shape: `{"detail": "..."}` or a structured object with `message` and
`policies`. Money is integer **cents**.

Base URLs in Compose: backend `http://backend:8001`, ledger `:8003`, policy
`:8004`, audit `:8005`, control `:8006`, sandbox `:8007`. Locally the same on
`127.0.0.1`.

## Backend (`apps/backend`) — the only route to the ledger

| Method | Path | Role | Purpose |
| --- | --- | --- | --- |
| GET | `/health` | none | liveness + service name |
| POST | `/auth/dev-token` | none (only when `ARGOS_DEV_AUTH=1`) | mint a development token |
| GET | `/state` | any authenticated | control-plane state, or `unreachable` |
| GET | `/vendors` | any authenticated | vendor master |
| POST | `/vendors` | `admin` | add a vendor |
| GET | `/runs?limit=50` | any authenticated | recent runs (1–200) |
| POST | `/runs` | any authenticated | upload an invoice and run the agent |
| GET | `/runs/{id}` | any authenticated | run detail incl. steps and approvals |
| POST | `/runs/{id}/approve` | `approver`, `admin` | approve → policy → ledger → audit |
| POST | `/runs/{id}/reject` | `approver`, `admin` | reject with a reason |

### POST /auth/dev-token

```json
{ "role": "approver", "sub": "dev-approver", "name": "Dev approver" }
```

`role` must be one of `admin`, `approver`, `clerk`, `auditor`. Returns
`{"token": "...", "role": "...", "expires_in": 28800}`. Disabled
(`404`) when `ARGOS_DEV_AUTH=0`.

### POST /runs

`multipart/form-data` with field `file`. Allowed suffixes: `.txt`, `.csv`,
`.json`, `.eml`; UTF-8 only; max 2 MiB.

Responses: `201` run object; `401` no token; `403` policy denied (run becomes
`needs_review`); `413` too large; `422` bad suffix or encoding; `423` frozen;
`503` policy/sandbox unavailable (run becomes `failed`).

Run object: `id`, `created_at`, `status`, `filename`, `trace_id`, `invoice`
(`vendor`, `invoice_number`, `invoice_date`, `due_date`, `amount_cents`,
`currency`, `warnings`), `proposal` (`amount_cents`, `currency`,
`vendor_name`, `debit_account`, `credit_account`, `description`,
`requires_review`, `warnings`), `vendor_id`, `ledger_txn_id`, `error`,
`steps[]`, `approvals[]`.

Statuses: `proposed`, `needs_review`, `posted`, `rejected`, `frozen`, `failed`.
Only `proposed` and `needs_review` accept a decision.

### POST /runs/{id}/approve

```json
{ "note": "matched PO 4471" }
```

Order: frozen check → record distinct approval → policy `ledger:post` → ledger
`POST /txns` (idempotency key = run id) → audit → status `posted`.
`403` with `{"message", "policies"}` when policy denies (e.g. one approver on a
large payment); the run stays open so a second approver can complete it.
`409` if the run is not awaiting approval; `423` if frozen; `503` if policy,
ledger or audit is unavailable.

### POST /runs/{id}/reject

```json
{ "note": "duplicate of INV-1001" }
```

`note` is required in practice for an auditable reason. Marks the run
`rejected` and writes an audit record. `409` if not awaiting approval.

## Ledger (`services/ledger`)

| Method | Path | Role | Purpose |
| --- | --- | --- | --- |
| GET | `/health` | none | liveness |
| GET | `/accounts` | any authenticated | chart of accounts |
| POST | `/txns` | `approver`, `admin` | post a balanced transaction |
| GET | `/txns?limit=` | any authenticated | recent transactions |
| GET | `/txns/{id}` | any authenticated | transaction and lines |
| GET | `/trial-balance` | any authenticated | debit/credit totals per account |

Seed accounts: `1000` Cash (asset), `2000` Accounts payable (liability),
`6100` Software expense, `6200` Office supplies, `6300` Professional services.

### POST /txns

```json
{
  "idempotency_key": "run_abc123",
  "description": "Invoice INV-1001 — Northwind Traders",
  "currency": "INR",
  "run_id": "run_abc123",
  "lines": [
    { "account": "6200", "debit_cents": 184000, "memo": "Office supplies" },
    { "account": "2000", "credit_cents": 184000, "memo": "Northwind Traders" }
  ]
}
```

At least two lines; each line has one side; debits must equal credits; every
account must exist. Returns `201` with the transaction, or the existing
transaction when the idempotency key was already used. `403` for `agent` and
`clerk`; `422` for an unbalanced or unknown-account posting. Updates and
deletes are impossible: SQLite triggers abort them.

## Policy (`services/policy`)

| Method | Path | Role | Purpose |
| --- | --- | --- | --- |
| GET | `/health` | none | liveness + policy count |
| GET | `/policies` | any authenticated | loaded policy ids and effects |
| POST | `/decision` | any authenticated | evaluate an action |
| GET | `/decisions?limit=` | any authenticated | decision log |

### POST /decision

```json
{
  "action": "ledger:post",
  "resource": { "type": "ledger_txn", "amount_cents": 750000 },
  "context": { "approver_count": 2, "mode": "normal" },
  "run_id": "run_abc123"
}
```

Returns `{"id", "decision": "permit"|"deny", "matched": [...], "reasons": [...],
"inputs_hash": "..."}`. Deny by default; any matching `forbid` denies; a permit
is required. The decision and a hash of its inputs are stored for replay.

Policy source: `services/policy/policies/argos.policy` (Cedar-shaped subset:
`permit`/`forbid "<id>" when <expr>;`, `and`, `or`, `not`, comparisons,
`principal.role`, `action`, `resource.*`, `context.*`).

## Audit (`services/audit_log`)

| Method | Path | Role | Purpose |
| --- | --- | --- | --- |
| GET | `/health` | none | liveness |
| POST | `/records` | `service`, `approver`, `admin` | append a record |
| GET | `/records?limit=` | `auditor`, `service`, `admin` | list records |
| GET | `/records/{seq}` | `auditor`, `service`, `admin` | one record |
| GET | `/verify` | `auditor`, `service`, `admin` | verify the hash chain |

Record body: `action`, `resource`, `decision`, `run_id`, `trace_id`, `payload`.
The service sets actor (from the token), `seq`, `prev_hash` and `hash`.
`/verify` returns `{"records": n, "intact": true, "broken_at": null}`.
Records cannot be updated or deleted; an NDJSON copy is appended under
`ARGOS_WORM_DIR`.

## Control plane (`services/control_plane`)

| Method | Path | Role | Purpose |
| --- | --- | --- | --- |
| GET | `/health` | none | liveness |
| GET | `/state` | any authenticated | current mode and reason |
| POST | `/state` | `admin` | set `normal`, `watch` or `freeze` |
| GET | `/events?limit=` | `admin` | state-change history |

```json
{ "mode": "freeze", "reason": "suspicious vendor change" }
```

`reason` is 3–300 characters and is audited. Mode is persisted, so restarts do
not silently unfreeze. Callers treat an unreachable control plane as `freeze`.

## Sandbox runner (`services/sandbox_runner`)

| Method | Path | Role | Purpose |
| --- | --- | --- | --- |
| GET | `/health` | none | liveness |
| POST | `/run` | `agent`, `service`, `admin` | parse untrusted text |

```json
{ "kind": "extract_text", "payload": "…", "timeout_seconds": 2.0 }
```

`kind` is one of `extract_text`, `parse_json`, `scrub_control_chars`. Input is
capped at `ARGOS_SANDBOX_MAX_BYTES` (default 2 MiB) and output at 64 000
characters. No environment or network access is exposed through this API.

## Common status codes

| Code | Meaning |
| --- | --- |
| 401 | missing or invalid bearer token |
| 403 | role not allowed, or policy denied |
| 409 | run is not in an actionable state |
| 413 | upload over 2 MiB |
| 422 | validation failure (type, encoding, unbalanced ledger) |
| 423 | Argos is frozen |
| 503 | a required dependency is unavailable; nothing was written |
