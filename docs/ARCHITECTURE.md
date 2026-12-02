# Architecture

## 1. Overview

Argos is six small services plus a console, all on one Docker network
(`argos-net`). Each service owns its data and exposes a JSON API. Nothing
shares a database; cross-service effects are explicit HTTP calls that can fail
and are handled fail-closed.

```
                    ┌──────────────────────────┐
  browser ──cookie──▶  console (Next.js :3000) │
                    └────────────┬─────────────┘
                                 │ server-side fetch + Bearer JWT
                    ┌────────────▼─────────────┐
                    │ backend :8001            │
                    │ runs, vendors, approvals │
                    └──┬────┬────┬────┬────┬───┘
                       │    │    │    │    │
        ┌──────────────▼┐ ┌─▼──┐ ┌▼────┐ ┌▼──────────┐ ┌▼────────────┐
        │ policy :8004  │ │ledg│ │audit│ │control    │ │sandbox      │
        │ decisions     │ │:8003│ │:8005│ │:8006      │ │:8007        │
        └───────────────┘ └────┘ └─────┘ └───────────┘ └─────────────┘
             SQLite        SQLite  SQLite  SQLite        stateless
```

## 2. Responsibilities

| Component | Owns | Never does |
| --- | --- | --- |
| console | Presentation, session cookie, server actions | Call the ledger directly |
| backend | Agent graph, run state, vendor master, approval orchestration | Write to the ledger without policy |
| policy | Policy parsing, deny-by-default decisions, decision log | Execute actions |
| ledger | Double-entry postings, balances, append-only triggers | Accept unbalanced or agent-authored postings |
| audit | Hash-chained record log, WORM mirror, chain verification | Allow update/delete |
| control-plane | Persisted mode (`normal`/`watch`/`freeze`), event log | Be optional: unreachable = frozen |
| sandbox-runner | Bounded parsing of untrusted text | Touch secrets, network, or files |

## 3. The agent run

`apps/backend/graph.py` implements a deterministic five-node graph:

```
ingest → extract → match_vendor → policy_check → propose
```

- **ingest** normalises the uploaded text; the sandbox may scrub control
  characters.
- **extract** pulls vendor, invoice number, dates, amount and currency with
  regex/heuristics and emits warnings for anything ambiguous.
- **match_vendor** compares the extracted vendor to the vendor master using
  names and aliases; unknown vendors become warnings, not guesses.
- **policy_check** asks the policy service `ledger:propose` as the `agent`
  principal. The agent has no path that skips this.
- **propose** builds debit/credit lines (`expense` / `2000 Accounts payable`)
  and a `requires_review` flag.

The graph records every node as a run step. Phase 3 swaps the implementation
for LangGraph nodes while keeping the contract (`execute` + step recorder).

## 4. Approval path

```
human approve
  → control plane reachable?            no  → 503, nothing happens
  → record distinct approval (idempotent)
  → policy: ledger:post (approver_count, amount)
      denied → run stays awaiting approval, reasons surfaced
  → ledger POST /txns  (idempotency_key, balanced postings)
  → audit POST /records (actor = approving human)
  → run status = posted
```

The ledger itself checks the role and balance. Even a bug in the backend cannot
make the `agent` role post: the ledger's `require("approver", "admin")`
dependency rejects it, and the policy set forbids it earlier.

## 5. Failure behaviour (fail closed)

| Failure | Behaviour |
| --- | --- |
| Control plane unreachable | Treated as `freeze`; actions return 503/423 |
| Policy unreachable | No proposal, no posting; 503 |
| Audit unreachable | Posting is not confirmed; run is not marked `posted` |
| Ledger rejects | Run stays awaiting approval with the rejection reason |
| Sandbox unavailable | Extraction fails safe; run is `failed` |

## 6. Storage

Phase 0 uses one SQLite file per service (WAL mode), owned by that service.
SQLite keeps the skeleton runnable with zero infrastructure, and the DDL/API
contract is written so Phase 1 can move each service to Postgres without
changing callers (see `DATABASE.md`).

The audit WORM mirror is an append-only NDJSON file under `ARGOS_WORM_DIR`.
It stands in for the MinIO bucket with object lock; the verification endpoint
reads the database chain, not the mirror.

## 7. Identity

`argos_core/auth.py` issues and verifies HS256 JWTs with claims
`sub`, `role`, `name`, `exp`. Roles: `admin`, `approver`, `clerk`, `auditor`,
`agent`, `service`. The agent obtains a short-lived `agent` token from the
backend; humans use the development sign-in. Phase 2 replaces the issuer with
Keycloak and workload identity with SPIRE, keeping the claim shape.

## 8. Deployment

`infra/compose/compose.yml` defines `argos-net`, per-service volumes, loopback
port bindings and healthchecks. Profiles:

- `core` — ledger, audit, policy, control, sandbox, backend
- `app` — console
- `governance` — policy, control, sandbox (included in core)
- `data` — ledger, audit (included in core)
- `observability` — Prometheus
- `identity` — reserved for Keycloak (Phase 2)

Images run as non-root. Only loopback ports are published.

## 9. Known gaps (deliberate, tracked)

1. SQLite → Postgres, with Alembic migrations and per-service schemas.
2. HS256 dev tokens → OIDC + SPIRE SVIDs; remove `ARGOS_DEV_AUTH`.
3. In-process sandbox → network-isolated, resource-capped container.
4. No outbox: approval and ledger posting are two calls, made safe by
   idempotency but not transactional. Phase 1 adds an outbox + reconciler.
5. No metrics/tracing endpoints yet (Phase 7).
6. No e2e browser test; `tests/e2e/README.md` describes the manual pass.
