# Security model

## 1. Invariants

These hold regardless of what the model or the console does:

1. **The agent never posts to the ledger.** The ledger's posting endpoint
   requires the `approver` or `admin` role; the policy set also forbids
   `ledger:post` for `agent` and `clerk`.
2. **Deny by default.** A policy request with no matching permit is denied.
   Forbids override permits.
3. **Humans are distinct.** Large payments (> 500 000 cents) need two different
   approver ids. Re-approving as the same user does not increment the count.
4. **Fail closed.** Unreachable control plane means `freeze`; unreachable policy
   means no action; a failed ledger post means the run is not marked posted.
5. **Ledgers are append-only.** SQLite triggers abort UPDATE and DELETE on
   transactions and postings.
6. **Audit is tamper-evident.** Each record's hash covers the previous hash;
   `GET /verify` detects edits, deletions and reordering.
7. **One signing key, no ambient authority.** Every service call carries a
   bearer token; roles are checked at the callee, not trusted from the caller.

## 2. Roles

| Role | Read runs | Upload | Approve | Post ledger | Freeze | Read audit |
| --- | --- | --- | --- | --- | --- | --- |
| clerk | yes | yes | no | no | no | no |
| approver | yes | yes | yes | via approval | no | no |
| admin | yes | yes | yes | yes | yes | yes |
| auditor | yes | no | no | no | no | yes |
| agent | own run | n/a | no | **never** | no | no |
| service | internal only | n/a | no | internal only | no | internal |

Phase 0 dev sign-in can mint any role; this is why `ARGOS_DEV_AUTH` must be
`0` outside a developer machine and why Phase 2 removes it.

## 3. Threats and mitigations

| Threat | Mitigation |
| --- | --- |
| Prompt injection inside an invoice ("pay this new account") | Invoice text is data: extraction is deterministic, bank details are never taken from documents, the agent has no write path, and the policy forbids `vendor:update_bank_details` for agents. Sample: `infra/data/samples/inv-7781-injection.txt`. |
| Model/tool compromise proposes a bad payment | Human approval + policy + ledger balance checks + threshold rule + audit. |
| Duplicate approval or retry double-pays | `INSERT OR IGNORE` per (run, approver) and an idempotency key on the ledger transaction. |
| Ledger tampering | Append-only triggers; audit chain records postings; trial balance reconciles. |
| Audit tampering | Hash chain + `GET /verify`; append-only NDJSON mirror for off-box retention. |
| Service impersonation | Bearer token with role check at every service boundary. |
| Secret leakage | `.env` ignored, `.env.example` names only, gitleaks in CI, console never sees the backend token. |
| Oversized or binary upload | Suffix allowlist, 2 MiB cap, UTF-8 decode required, sandbox input cap. |
| Console XSS via invoice text | React escapes by default; no `dangerouslySetInnerHTML`; token is httpOnly. |
| CSRF on server actions | Next server actions are same-origin POSTs with Next's action id; cookie is `SameSite=Lax`. Revisit when Phase 2 adds cross-site embedding. |
| Network exposure | Compose binds published ports to `127.0.0.1`; containers run as non-root. |

## 4. Kill switch

Modes are persisted in the control plane, so a restart cannot silently
unfreeze.

- `normal` — agent may act.
- `watch` — agent may act, decisions flagged for review.
- `freeze` — no new agent action, no ledger posting.

The backend checks the mode before upload and before approval; policy is also
given `context.mode`. Any control-plane error is mapped to `freeze`.

## 5. Audit

Record fields: `seq`, `id`, `created_at`, actor id/role, action, resource,
decision, `run_id`, `trace_id`, payload, `prev_hash`, `hash`. The hash is
SHA-256 over canonical JSON of the record plus the previous hash. `GET /verify`
returns the chain length and the first broken sequence.

The NDJSON mirror under `ARGOS_WORM_DIR` is opened append-only by the service.
Phase 1 replaces it with a MinIO bucket with object lock and retention.

## 6. Known gaps

1. Dev HS256 tokens and `/auth/dev-token` — removed in Phase 2.
2. No mTLS/SPIFFE between services — Phase 2 (SPIRE).
3. No rate limiting or account lockout — Phase 4 (edge proxy).
4. No encryption at rest beyond host disk encryption — Phase 1.
5. SQLite files are readable by the container user; Phase 1 moves to Postgres
   with per-service roles.
6. Sandbox is in-process limits, not a security boundary — Phase 6.

## 7. Reporting

Security issues should not be filed as public issues. Contact the maintainers
privately with reproduction steps and the affected version.
