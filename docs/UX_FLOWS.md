# UX flows

The console is a Next.js server-rendered app. The browser holds only the
session cookie (`argos_token`, httpOnly); every backend call is made
server-side with that token.

## 1. Sign in (development)

1. `/login` offers four roles: clerk, approver, admin, auditor.
2. The form posts to the `login` server action, which calls
   `POST /auth/dev-token` on the backend and stores the returned JWT in an
   httpOnly cookie.
3. Redirect to `/runs`.

The role shown in the header is decoded from the token **for display only**;
authorisation is always re-checked by the backend and policy service.

Phase 2 replaces this screen with Keycloak OIDC. The flow after callback is
unchanged.

## 2. Upload and triage

1. `/runs` shows the kill-switch state and an upload form.
2. Selecting a file and pressing **Run the agent** posts multipart `file` to
   `POST /runs`.
3. The backend runs `ingest → extract → match_vendor → policy_check → propose`
   and returns a run. Each step is persisted with status, detail and duration.
4. The console redirects to `/runs/{id}`.

Run detail shows:

- invoice header (vendor, number, dates, amount, currency);
- the proposal (debit/credit accounts, description, warnings);
- step timeline with per-step status;
- approvals collected so far;
- for `proposed` / `needs_review`: **Approve** and **Reject** forms.

Failure surfaces:

| Backend response | UI |
| --- | --- |
| 403 policy denied | Banner with the matched policy ids; run is `needs_review` |
| 423 frozen | Banner: frozen by control plane, uploads blocked |
| 422 unsupported type / not UTF-8 | Upload error banner with the reason |
| 413 over 2 MiB | Upload error banner |
| 503 policy/audit unavailable | Run is `failed`; banner explains the dependency |

## 3. Approval

1. Approver opens a run in `proposed` / `needs_review`.
2. Press **Approve** (optional note). The action calls
   `POST /runs/{id}/approve`.
3. Backend order is deliberate: control-plane freeze check → record approval
   (idempotent per approver) → policy decision `ledger:post` → ledger posting →
   audit record → run status `posted`.
4. If policy denies (e.g. one approver on a large payment), the run stays
   awaiting approval and the matched policy is shown. A second, different
   approver can then approve; the retry is safe because the ledger posting
   carries an idempotency key.
5. If the ledger or audit is unavailable, nothing is posted and the run is not
   marked `posted`.

Amounts above ₹5,00,000 (500 000 cents) require **two distinct approvers**.
Approving twice as the same user does not count twice.

## 4. Rejection

Reject requires a note. It records an audit entry, marks the run `rejected`,
and removes it from the approval queue. Rejected runs are immutable; there is
no "un-reject".

## 5. Kill switch (admin only)

`/runs` shows `normal`, `watch` or `freeze`, who set it and when.

- **Freeze** requires a reason of at least 3 characters and is audited.
- While frozen, uploads return 423, approvals return 423, and the agent takes
  no new action. In-flight work finishes only up to the next freeze check.
- **Resume** returns to `normal`; **Watch** lets work continue with every
  decision flagged for review.
- Non-admins see the state but no controls.
- If the control plane is unreachable, the console shows "fails closed" and
  the backend treats the mode as `freeze`.

## 6. Audit review (auditor)

The auditor role is read-only. `GET /verify` on the audit service walks the
hash chain and reports the first broken sequence, if any; records are listed
and fetched by sequence. The ledger's trial balance and transaction detail are
readable with the same token. Auditors cannot approve, reject or freeze.

## 7. Empty, loading and error states

- No runs: "No invoices yet. Upload one to see the agent propose a payment."
- Backend unreachable during list: empty run table plus the frozen/unreachable
  banner — the UI never implies work succeeded when it could not read state.
- Every destructive-looking action (freeze, reject) asks for a reason, which is
  stored in the audit record.
