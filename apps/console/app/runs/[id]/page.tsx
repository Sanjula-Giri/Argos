import Link from "next/link";
import { notFound } from "next/navigation";

import { approveRun, logout, rejectRun } from "@/app/actions";
import { ApiError, Run, currentRole, getJson, money } from "@/lib/api";

export const dynamic = "force-dynamic";

const AWAITING = new Set(["proposed", "needs_review"]);

export default async function RunPage({
  params,
  searchParams,
}: {
  params: Promise<{ id: string }>;
  searchParams: Promise<{ error?: string }>;
}) {
  const [{ id }, { error }] = await Promise.all([params, searchParams]);
  let run: Run;
  try {
    run = await getJson<Run>(`/runs/${id}`);
  } catch (caught) {
    if (caught instanceof ApiError && caught.status === 404) notFound();
    throw caught;
  }
  const role = await currentRole();
  const canDecide = role === "approver" || role === "admin";
  const warnings = run.proposal?.warnings ?? run.invoice.warnings ?? [];

  return (
    <main className="shell">
      <div className="topbar">
        <span className="wordmark">Argos</span>
        <div className="row">
          <Link href="/runs">← All runs</Link>
          <span className="muted">Signed in as {role ?? "unknown"}</span>
          <form action={logout}>
            <button type="submit">Sign out</button>
          </form>
        </div>
      </div>

      {error ? <div className="banner banner-error">{error}</div> : null}

      <section className="card">
        <div className="row" style={{ justifyContent: "space-between" }}>
          <h2>Run {run.id}</h2>
          <span className={`badge badge-${run.status}`}>{run.status.replace("_", " ")}</span>
        </div>
        <div className="grid">
          <div>
            <div className="muted">Vendor</div>
            <div>{run.proposal?.vendor_name ?? run.invoice.vendor ?? "unknown"}</div>
          </div>
          <div>
            <div className="muted">Invoice</div>
            <div className="mono">{run.invoice.invoice_number ?? "—"}</div>
          </div>
          <div>
            <div className="muted">Amount</div>
            <div className="mono">{money(run.proposal?.amount_cents, run.proposal?.currency)}</div>
          </div>
          <div>
            <div className="muted">File</div>
            <div className="mono">{run.filename}</div>
          </div>
          <div>
            <div className="muted">Trace</div>
            <div className="mono">{run.trace_id}</div>
          </div>
          <div>
            <div className="muted">Ledger entry</div>
            <div className="mono">{run.ledger_txn_id ?? "not posted"}</div>
          </div>
        </div>
        {warnings.length > 0 ? (
          <div className="banner banner-freeze" style={{ marginTop: "16px", marginBottom: 0 }}>
            Needs a human look: {warnings.join(", ")}
          </div>
        ) : null}
      </section>

      {run.proposal ? (
        <section className="card">
          <h2>Proposed entry</h2>
          <table>
            <thead>
              <tr>
                <th>Account</th>
                <th>Debit</th>
                <th>Credit</th>
              </tr>
            </thead>
            <tbody>
              <tr>
                <td className="mono">{run.proposal.debit_account}</td>
                <td className="mono">{money(run.proposal.amount_cents, run.proposal.currency)}</td>
                <td className="mono">—</td>
              </tr>
              <tr>
                <td className="mono">{run.proposal.credit_account}</td>
                <td className="mono">—</td>
                <td className="mono">{money(run.proposal.amount_cents, run.proposal.currency)}</td>
              </tr>
            </tbody>
          </table>
          <p className="muted">{run.proposal.description}</p>
        </section>
      ) : null}

      <section className="card">
        <h2>Agent steps</h2>
        <table>
          <thead>
            <tr>
              <th>Node</th>
              <th>Status</th>
              <th>Detail</th>
              <th>Took</th>
            </tr>
          </thead>
          <tbody>
            {(run.steps ?? []).map((step) => (
              <tr key={`${step.node}-${step.created_at ?? step.detail}`}>
                <td className="mono">{step.node}</td>
                <td>{step.status}</td>
                <td className="muted">{step.detail}</td>
                <td className="mono">{step.duration_ms} ms</td>
              </tr>
            ))}
          </tbody>
        </table>
        {(run.approvals ?? []).length > 0 ? (
          <p className="muted" style={{ marginTop: "12px" }}>
            Approvals: {(run.approvals ?? []).map((approval) => approval.approver_id).join(", ")}
          </p>
        ) : null}
      </section>

      {AWAITING.has(run.status) ? (
        <section className="card">
          <h2>Human decision</h2>
          {canDecide ? (
            <div className="row">
              <form action={approveRun} className="row">
                <input type="hidden" name="run_id" value={run.id} />
                <input name="note" placeholder="Approval note (optional)" />
                <button className="primary" type="submit">
                  Approve and post to ledger
                </button>
              </form>
              <form action={rejectRun} className="row">
                <input type="hidden" name="run_id" value={run.id} />
                <input name="note" placeholder="Why is this rejected?" />
                <button className="danger" type="submit">
                  Reject
                </button>
              </form>
            </div>
          ) : (
            <p className="muted">Only an approver or admin can post this invoice to the ledger.</p>
          )}
        </section>
      ) : null}
    </main>
  );
}
