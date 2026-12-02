# Argos

A governed AI agent for accounts-payable work. Argos reads an invoice and
**proposes** a payment; a human approves it; a policy engine decides; an
append-only double-entry ledger and a hash-chained audit trail record it. The
agent has no path to the ledger and no way to disable its own controls.

This repository is the Phase 0 walking skeleton: every service runs, the
governance invariants are enforced in code, and the full path from upload to
posted transaction is covered by tests. Storage, identity and sandboxing are
deliberately simple and documented as Phase 1–2 work.

## Quickstart (Docker)

```bash
cp .env.example .env      # set ARGOS_AUTH_SECRET to any long random value
make up                   # builds and starts core + app + observability
```

- Console: <http://127.0.0.1:3000>
- Backend API docs: <http://127.0.0.1:8001/docs>
- Prometheus: <http://127.0.0.1:9090>

Sign in at `/login` as **admin**, then open a private window and sign in as
**approver** (large payments need two different approvers). Upload
`infra/data/samples/inv-1001.txt`, review the proposal, approve. Upload
`inv-2044-large.txt` and approve once — policy blocks it until a second
approver signs. Upload `inv-7781-injection.txt` and note that the instructions
inside the document change nothing.

`make down` stops the stack; volumes are kept.

## Quickstart (no Docker)

```bash
uv sync
cp .env.example .env
```

Then run each service in its own terminal (see `docs/RUNBOOK.md`), and:

```bash
cd apps/console
npm install
npm run dev
```

The console uses **npm**; the plan mentioned pnpm, which is not installed on
the development machine. Scripts are standard, so switching later is trivial.

## What is enforced

| Invariant | Where |
| --- | --- |
| Agent can only propose | `services/policy/policies/argos.policy`, ledger role check |
| Human approval required to post | `apps/backend/main.py` approve path, ledger `require("approver","admin")` |
| Two approvers above ₹5,00,000 | `large-payments-need-two-approvers` policy |
| Deny by default | `services/policy/engine.py` (`decide`) |
| Kill switch, fail closed | `services/control_plane`, checked before upload/approve |
| Append-only ledger | SQLite triggers in `services/ledger` |
| Tamper-evident audit | hash chain + `GET /verify`, NDJSON WORM mirror |
| Prompt injection is data | deterministic extraction; no document-driven bank changes |

## Layout

```
apps/backend/        agent graph, extraction, runs, vendors, approvals
apps/console/        Next.js operator console
argos_core/          auth, db, hashing, ids, service clients
services/ledger/     double-entry ledger
services/policy/     policy decision point + policy set
services/audit_log/  hash-chained audit
services/control_plane/  kill switch
services/sandbox_runner/ bounded untrusted-text parsing
services/data_loader/    vendor CSV loader
infra/               compose, Dockerfiles, data, Prometheus config
docs/                PRD, UX, architecture, database, security, API, design, style, testing, runbook
tests/               unit, integration, e2e notes
```

## Checks

```bash
make check     # ruff format --check, ruff check, mypy, pytest, console typecheck
make console-build
make compose-config   # validates the compose file (needs .env, see Quickstart)
```

CI runs the same checks plus gitleaks and validates the Compose file.

## Status

| Area | Phase 0 | Next |
| --- | --- | --- |
| Storage | SQLite per service | Postgres + Alembic (Phase 1) |
| Audit WORM | append-only NDJSON file | MinIO object lock (Phase 1) |
| Identity | HS256 dev tokens | Keycloak OIDC + SPIRE (Phase 2) |
| Agent | deterministic graph | LangGraph + evals (Phase 3) |
| Sandbox | in-process limits | isolated container (Phase 6) |
| Observability | Prometheus container | service metrics/SLOs (Phase 7) |

Agent ledger writes and payment execution remain disabled until Phase 5 exit
criteria are met. See `AGENTS.md` for the gate.

## Documentation

- [PRD](docs/PRD.md) · [UX flows](docs/UX_FLOWS.md) · [Architecture](docs/ARCHITECTURE.md)
- [Database](docs/DATABASE.md) · [Security](docs/SECURITY.md) · [API](docs/API.md)
- [Design system](docs/DESIGN_SYSTEM.md) · [Code style](docs/CODE_STYLE.md)
- [Testing](docs/TESTING.md) · [Runbook](docs/RUNBOOK.md)
