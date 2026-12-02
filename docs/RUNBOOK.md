# Runbook

## Start

```bash
cp .env.example .env          # then set ARGOS_AUTH_SECRET
make install                  # uv sync + npm install
make up                       # compose: core, app, governance, observability
```

Endpoints: console `http://127.0.0.1:3000`, backend docs
`http://127.0.0.1:8001/docs`, Prometheus `http://127.0.0.1:9090`.

Sign in at `/login` as `admin` first (to own the kill switch), then as
`approver` in a private window to approve a second time on large payments.

Without Docker:

```bash
uv sync
uvicorn services.ledger.main:app --port 8003
uvicorn services.policy.main:app --port 8004
uvicorn services.audit_log.main:app --port 8005
uvicorn services.control_plane.main:app --port 8006
uvicorn services.sandbox_runner.main:app --port 8007
uvicorn apps.backend.main:app --port 8001
cd apps/console && npm run dev
```

## Stop

```bash
make down                     # keeps volumes and data
docker compose -f infra/compose/compose.yml down -v   # deletes data
```

## Health

```bash
curl -s localhost:8001/health
curl -s localhost:8006/state
curl -s localhost:8005/verify
```

`/verify` must report an intact chain. A non-zero `broken_at` is an incident:
stop postings by freezing, preserve the database and WORM mirror, then
investigate from the reported sequence.

## Common failures

| Symptom | Cause | Action |
| --- | --- | --- |
| Upload returns 423 | Kill switch is `freeze` | Admin: `/runs` → Resume, or `POST /state {"mode":"normal","reason":"…"}` |
| Every action returns 503 | Policy or control plane down | `make ps`; check health; fix before resuming |
| Approval denied, no ledger txn | Policy denied (threshold, role) | Read the matched policy ids; get a second approver if large |
| Ledger rejects "unbalanced" | Proposal lines do not sum to zero | Bug: capture the run id and proposal; do not hand-edit the ledger |
| Audit verify fails | Tampering or storage corruption | Freeze, preserve evidence, escalate |
| Compose refuses to start | `ARGOS_AUTH_SECRET` unset | Set it in `.env`; the stack intentionally has no default |
| Console cannot reach backend | Wrong `ARGOS_BACKEND_URL` | In Compose it is `http://backend:8001`; locally `http://127.0.0.1:8001` |

## Freeze drill (quarterly)

1. As admin, set `freeze` with reason "drill".
2. Confirm an upload returns 423 and an approval returns 423.
3. Confirm audit records the state change.
4. Set `normal` and confirm one approval succeeds.
5. Record the drill time in the audit export.

## Backup and restore

Phase 0 keeps data in Docker named volumes (`ledger-data`, `audit-data`,
`policy-data`, `control-data`, `backend-data`). Back up by copying the SQLite
files with the stack stopped, plus the WORM directory. Restore the files and
start the stack; the services create missing tables but never reset existing
ones. Phase 1 replaces this with Postgres backups and object-lock retention.

## Rotating the signing key

Changing `ARGOS_AUTH_SECRET` invalidates every session; users sign in again.
Rotate by editing `.env`, then `make up`. Phase 2 replaces the shared key with
Keycloak key rotation.

## Incident checklist

1. Freeze (`POST /state` as admin) and note the time.
2. Export `/verify`, the affected runs, and the ledger transactions.
3. Identify whether the ledger or audit was written without approval.
4. Fix forward only after a human has reviewed the evidence; never edit the
   ledger or audit tables.
5. Add a regression test before closing.
