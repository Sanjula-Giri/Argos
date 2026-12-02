# Code style

## Python

- Python 3.12, `from __future__ import annotations` in every module.
- Ruff is the formatter and linter: line length 100, rules `E,F,I,UP,B`;
  `B008` is ignored because FastAPI bodies are defaults. Tests may exceed the
  line limit only inside policy-DSL fixture strings
  (`[tool.ruff.lint.per-file-ignores]`).
- mypy runs over `argos_core`, `services`, `apps/backend`, `tests`.
- Types on public functions and dataclasses for state. Use `Any` at HTTP
  boundaries; do not leak untyped dicts into domain logic without a comment.
- Pydantic models for request bodies; plain dicts are for responses.
- Raise `HTTPException` with a status and a short, user-facing `detail`.
  Never include secrets, tokens or raw document contents in errors.
- Service-to-service calls use `argos_core.clients`; it raises
  `ServiceUnavailable`, which callers must translate into a fail-closed
  response. Do not call `httpx` directly from services.
- Time is `datetime.now(UTC).isoformat()`; ids come from `argos_core.ids`
  (`run_…`, `txn_…`, `aud_…`) — never invent ad-hoc formats.
- Logs go to stdout. Structured fields, no invoice bodies, no tokens.

### Module layout

```
argos_core/     shared: auth, db, hashing, ids, clients
services/<svc>/ main.py (FastAPI), domain modules, policies/
apps/backend/   agent graph, extraction, run/vendor store
tests/          unit/ (pure logic) and integration/ (real HTTP)
```

Each service is an independently runnable FastAPI app with a `lifespan` that
initialises its own database. Cross-service imports are limited to
`argos_core`; importing another service's module is a design smell.

### SQL

- Parameterised queries only.
- DDL is idempotent (`CREATE TABLE IF NOT EXISTS`), executed via
  `execute_script` because triggers contain semicolons.
- Money is integer cents. Never floats.
- Ledger and audit tables are append-only; updates belong in a new row.

## TypeScript / Next.js

- Strict TypeScript; `npm run typecheck` must pass.
- Server components by default. `"use server"` actions only in
  `app/actions.ts`.
- The browser never receives the backend token: it lives in an httpOnly
  cookie and is read with `cookies()` in server code.
- All backend access goes through `lib/api.ts` so error shape and auth are
  consistent.
- No `any`; narrow `unknown` from JSON at the edge.
- Client-side role checks are display-only. Authorisation is server-side.
- Styling uses CSS custom properties in `globals.css`; no inline hex colours.

## Naming

- Services: `argos-<name>` in Compose, `<name>` module directory.
- Environment variables: `ARGOS_<AREA>_<NAME>`.
- Policy ids: kebab-case sentences (`large-payments-need-two-approvers`).
- Run statuses: lowercase snake case (`needs_review`).

## Commit and review

- One logical change per commit; tests with the behaviour.
- `make check` must pass locally before review.
- Do not weaken lint/type/test configuration to land a change. If a rule is
  wrong, change it deliberately with a comment explaining why.
