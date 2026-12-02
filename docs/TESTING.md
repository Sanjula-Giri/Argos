# Testing

## Layers

| Layer | Location | What it proves |
| --- | --- | --- |
| Unit | `tests/unit` | Policy semantics, ledger balance rules, hash chain, extraction |
| Integration | `tests/integration` | Real HTTP across all six services, end-to-end flows |
| Static | CI | Ruff, mypy, `tsc`, `next build`, `docker compose config`, gitleaks |
| E2E | `tests/e2e` (manual, documented) | The Compose stack in a browser |

## Running

```bash
uv sync                     # once
.venv/Scripts/python -m pytest        # Windows
.venv/bin/python -m pytest            # macOS/Linux
make check                            # lint + types + tests + console types
```

The integration fixture starts every service on an ephemeral loopback port in
a background uvicorn thread and points `ARGOS_*_URL` at them. No Docker is
needed for tests. Each test session gets a temporary directory for databases
and the WORM mirror (`tests/conftest.py`), so runs are isolated and leave no
`data/` behind.

`httpx.ASGITransport` is not used: in httpx 0.29 it is async-only and does not
work with the synchronous client. Real sockets keep the test path identical to
production, including request serialisation and status codes.

## What is covered

Unit:

- policy parser (precedence, `not`, comparisons, comments, syntax errors);
- deny-by-default, permit/forbid precedence, threshold and approver-count rules;
- ledger rejects unbalanced postings and unknown accounts;
- audit chain detects mutation/deletion;
- extraction handles formats, missing fields and prompt-injection text.

Integration (`test_walking_skeleton.py`):

- full flow: upload → proposal → approve → balanced ledger txn → audit record;
- freeze blocks uploads and approvals, and resume restores them;
- a large payment stays blocked after one approver and posts after a second;
- the agent cannot post to the ledger (403 at the ledger);
- injected instructions produce warnings, never a changed bank account;
- sandbox enforces allow-listed kinds and input limits;
- audit `GET /verify` is green; vendor CSV loader is idempotent.

## Rules for new tests

1. Test behaviour at a service boundary, not private helpers.
2. Never mock the policy service in an integration test: the deny path is the
   product.
3. Fixed ids and `time.sleep` are forbidden; wait on state, not the clock.
4. Assert on status codes **and** on the governance artefact (ledger row, audit
   record, decision row).
5. A failing test is never skipped to make CI green. If it is flaky, fix the
   race.

## CI

`.github/workflows/ci.yml` runs four jobs on every push and pull request:
`python` (uv sync --frozen, ruff format --check, ruff check, mypy, pytest),
`console` (npm ci, typecheck, build), `compose` (config validation with a CI
secret), and `secrets` (gitleaks with full history).

## Gaps

- No browser automation; the console is compile-checked and manually reviewed.
- No load or chaos testing.
- Postgres migration will need a second test matrix (Phase 1).
