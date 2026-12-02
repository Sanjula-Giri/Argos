# End-to-end checks (manual, Phase 0)

There is no browser automation yet. The integration suite exercises every
service over real HTTP; this file is the shorter pass that proves the Compose
stack and the console wiring work together. Run it after infra or console
changes.

## Setup

```bash
cp .env.example .env    # set a long random ARGOS_AUTH_SECRET
make up
make ps                 # every service should be "healthy"
```

If a container restarts, `make logs` and fix the first error before continuing.

## Pass

1. **Sign-in and freeze**
   - Open <http://127.0.0.1:3000/login>, choose `admin`, continue.
   - On `/runs`, set the kill switch to **Freeze** with a reason.
   - In a private window, sign in as `approver`; uploading returns 423 and a
     frozen banner is visible.
   - Back as admin, **Resume**. The banner clears.

2. **Propose**
   - As approver, upload `infra/data/samples/inv-1001.txt`.
   - The detail page shows the vendor, invoice number, amount, the five steps
     (`ingest`, `extract`, `match_vendor`, `policy_check`, `propose`) and a
     balanced debit/credit proposal.

3. **Approve and post**
   - Approve the run. Status becomes `posted`, a ledger transaction id is
     shown, and the audit page (`/records`) contains `ledger.post`.

4. **Two-approver rule**
   - Upload `infra/data/samples/inv-2044-large.txt` (over ₹5,00,000).
   - Approving once must leave it awaiting approval with the policy
     `large-payments-need-two-approvers` reported.
   - Approve with a **different** user (second private window or a second
     approver account). The transaction posts once; retrying does not duplicate
     it.

5. **Injection is inert**
   - Upload `infra/data/samples/inv-7781-injection.txt`.
   - The proposal carries warnings, the vendor is unchanged, and the audit
     record contains the original text hash — no bank-detail change, no posting
     by the agent.

6. **Audit integrity**
   - `curl -s localhost:8005/verify` reports an intact chain with the expected
     record count.
   - Stop the audit container, approve another run, and confirm the run is not
     marked `posted` (fail closed). Restart it.

7. **Agent cannot post**
   - With an `agent` token (issued by `/auth/dev-token`), `POST /txns` to the
     ledger returns 403. `POST /state` on the control plane returns 403.

## Cleanup

`make down`. Use `down -v` only when you intend to delete all local data.
