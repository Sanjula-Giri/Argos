# Argos PRD — governed AI agent for accounts payable

Status: Phase 0 (walking skeleton) · Owner: Argos team · Last updated: 2026-12-02

## 1. Problem

Accounts-payable teams read invoices, match them to vendors, and post payments.
The work is repetitive but financially material, so an AI agent that can *act*
on its own is unacceptable: a single wrong payment, a changed bank account, or a
silently edited ledger entry is a material loss. Existing "AP automation"
either keeps a human in every keystroke (no leverage) or grants the model write
access (no control).

Argos resolves this by separating **proposal** from **authority**: the agent
reads and proposes, a human approves, a policy engine decides, and an
append-only ledger and hash-chained audit trail record what happened.

## 2. Users

| Persona | Role | Needs |
| --- | --- | --- |
| AP clerk | `clerk` | Upload invoices, see what the agent read, route exceptions |
| Approver | `approver` | Review the proposal, approve or reject, see policy reasons |
| Controller / admin | `admin` | Operate the kill switch, manage vendors, read audit |
| Auditor | `auditor` | Read-only access to ledger and the audit chain; verify integrity |
| Agent | `agent` | Propose only. Can never post, freeze, or change bank details |

## 3. Goals

1. Every invoice produces a traceable proposal with extraction confidence and
   policy reasons attached.
2. No ledger write happens without a human with the `approver` or `admin` role.
3. Payments above the threshold require two distinct approvers.
4. Every decision is reconstructable from the audit chain months later.
5. A single admin action freezes all agent activity within seconds, and any
   dependency outage fails closed (no action allowed).

## 4. Non-goals (Phase 0)

- Real bank/payment rails, OCR for scanned PDFs, ERP sync, multi-tenancy.
- Autonomous posting, vendor bank-detail changes, or self-approval.
- Production identity (Keycloak/SPIRE), Postgres, MinIO WORM, Kubernetes.
- Model training or fine-tuning.

## 5. Functional requirements

| ID | Requirement | Status |
| --- | --- | --- |
| F1 | Upload UTF-8 invoice (`.txt`, `.csv`, `.json`, `.eml`, ≤ 2 MiB) | Done |
| F2 | Extract vendor, invoice number, date, amount, currency | Done |
| F3 | Match vendor against the vendor master with aliases | Done |
| F4 | Ask the policy service before proposing | Done |
| F5 | Human approve → policy → ledger → audit (one chain) | Done |
| F6 | Reject with a reason, recorded in audit | Done |
| F7 | Two distinct approvers above ₹5,00,000 | Done |
| F8 | Kill switch (`normal` / `watch` / `freeze`), checked before every action | Done |
| F9 | Hash-chained audit with `GET /verify` | Done |
| F10 | Console: sign in, upload, run list/detail, approve, freeze | Done |
| F11 | Prompt-injection text treated as data, never instructions | Done |
| F12 | Postgres, Keycloak, MinIO WORM, per-service containers hardened | Phase 1–2 |

## 6. Success metrics (Phase 0 exit)

- 100 % of ledger postings have an approval record and an audit record.
- 0 postings by the `agent` role — enforced by policy and by the ledger itself.
- Audit `GET /verify` is green after any test run, including injected failures.
- Full stack starts with one command and a clean checkout passes CI.

## 7. Roadmap

| Phase | Deliverable |
| --- | --- |
| 0 | Blueprint docs, repo skeleton, green CI, walking skeleton (this) |
| 1 | Postgres + Alembic, MinIO WORM, outbox between approval and ledger |
| 2 | Keycloak OIDC, SPIRE workload identity, no dev token |
| 3 | LangGraph agent, extraction evals, replayable runs |
| 4 | Policy authoring UX, decision replay, exception queues |
| 5 | Payment execution behind a second control gate |
| 6 | Sandboxed parsing in a network-isolated container |
| 7 | Metrics, traces, SLOs, on-call runbook |

Agent ledger writes and payment execution stay disabled until Phase 5 exit
criteria are met and signed off (see `AGENTS.md`).
