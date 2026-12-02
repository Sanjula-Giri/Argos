import Link from "next/link";
import { notFound } from "next/navigation";

import { approveRun, rejectRun } from "@/app/actions";
import { ApiError, Run, RunStep, currentRole, getJson, money } from "@/lib/api";

export const dynamic = "force-dynamic";

const AWAITING = new Set(["proposed", "needs_review"]);

function stepDot(status: string): string {
  const value = status.toLowerCase();
  if (value.includes("fail") || value.includes("error") || value.includes("deny")) return "dot-deny";
  if (value.includes("warn") || value.includes("review")) return "dot-warn";
  if (value.includes("ok") || value.includes("done") || value.includes("success")) return "dot-ok";
  return "dot-accent";
}

function Steps({ steps }: { steps: RunStep[] }) {
  if (steps.length === 0) {
    return <p className="muted small">No steps recorded.</p>;
  }
  return (
    <ol className="timeline">
      {steps.map((step) => (
        <li className="timeline-item" key={`${step.node}-${step.created_at ?? step.detail}`}>
          <span className={`timeline-dot ${stepDot(step.status)}`} aria-hidden="true" />
          <div className="timeline-body">
            <div className="timeline-head">
              <span className="step-name">{step.node}</span>
              <span className="step-status">{step.status}</span>
              <span className="step-meta">{step.duration_ms} ms</span>
            </div>
            {step.detail ? <div className="timeline-detail">{step.detail}</div> : null}
          </div>
        </li>
      ))}
    </ol>
  );
}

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
  const vendor = run.proposal?.vendor_name ?? run.invoice.vendor ?? "unknown";
  const approvals = run.approvals ?? [];

  return (
    <main className="shell">
      <div className="page-head">
        <div>
          <p className="eyebrow">
            <Link href="/runs" className="crumb">
              &larr; Queue
            </Link>
          </p>
          <h1 className="page-title">{run.invoice.invoice_number ?? run.filename}</h1>
          <p className="page-sub">
            {vendor} &middot; created {new Date(run.created_at).toLocaleString()}
          </p>
        </div>
        <span className={`badge badge-${run.status}`}>{run.status.replace("_", " ")}</span>
      </div>

      {error ? <div className="banner banner-error">{error}</div> : null}
      {run.error ? <div className="banner banner-error">{run.error}</div> : null}
      {warnings.length > 0 ? (
        <div className="banner banner-warn">
          Needs a human look: {warnings.join(", ")}
        </div>
      ) : null}

      <div className="detail">
        <div>
          {run.proposal ? (
            <section className="card">
              <div className="card-head">
                <h2>Proposed entry</h2>
                <span className="muted small">
                  {run.proposal.requires_review ? "Flagged for review" : "Policy checks passed"}
                </span>
              </div>
              <div className="table-wrap">
                <table>
                  <thead>
                    <tr>
                      <th>Account</th>
                      <th className="num">Debit</th>
                      <th className="num">Credit</th>
                    </tr>
                  </thead>
                  <tbody>
                    <tr>
                      <td className="mono">{run.proposal.debit_account}</td>
                      <td className="mono num">
                        {money(run.proposal.amount_cents, run.proposal.currency)}
                      </td>
                      <td className="mono num muted">—</td>
                    </tr>
                    <tr>
                      <td className="mono">{run.proposal.credit_account}</td>
                      <td className="mono num muted">—</td>
                      <td className="mono num">
                        {money(run.proposal.amount_cents, run.proposal.currency)}
                      </td>
                    </tr>
                  </tbody>
                </table>
              </div>
              <p className="muted small proposal-note">{run.proposal.description}</p>
            </section>
          ) : null}

          <section className="card">
            <div className="card-head">
              <h2>Agent steps</h2>
              <span className="muted small">{(run.steps ?? []).length} recorded</span>
            </div>
            <Steps steps={run.steps ?? []} />
          </section>

          {AWAITING.has(run.status) ? (
            <section className="card">
              <div className="card-head">
                <h2>Human decision</h2>
                <span className="muted small">Approving posts to the ledger immediately</span>
              </div>
              {canDecide ? (
                <div className="decision">
                  <form action={approveRun} className="decision-form">
                    <h3>Approve and post</h3>
                    <p>Your identity is recorded against this payment.</p>
                    <input type="hidden" name="run_id" value={run.id} />
                    <input name="note" placeholder="Approval note (optional)" />
                    <button className="primary" type="submit">
                      Approve and post to ledger
                    </button>
                  </form>
                  <form action={rejectRun} className="decision-form">
                    <h3>Reject</h3>
                    <p>The run is closed and cannot be un-rejected.</p>
                    <input type="hidden" name="run_id" value={run.id} />
                    <input name="note" placeholder="Why is this rejected?" />
                    <button className="danger" type="submit">
                      Reject
                    </button>
                  </form>
                </div>
              ) : (
                <p className="muted small">
                  Only an approver or admin can post this invoice to the ledger.
                </p>
              )}
            </section>
          ) : null}
        </div>

        <aside className="detail-side">
          <section className="card">
            <div className="card-head">
              <h2>Amount</h2>
            </div>
            <div className="amount">
              {money(run.proposal?.amount_cents, run.proposal?.currency)}
            </div>
            <div className="kv">
              <span className="kv-label">Vendor</span>
              <span className="kv-value">{vendor}</span>
            </div>
            <div className="kv">
              <span className="kv-label">Invoice</span>
              <span className="kv-value mono">{run.invoice.invoice_number ?? "—"}</span>
            </div>
            <div className="kv kv-stacked">
              <span className="kv-label">File</span>
              <span className="kv-value mono">{run.filename}</span>
            </div>
            <div className="kv kv-stacked">
              <span className="kv-label">Run</span>
              <span className="kv-value mono">{run.id}</span>
            </div>
          </section>

          <section className="card">
            <div className="card-head">
              <h2>Ledger and trace</h2>
            </div>
            <div className="kv kv-stacked">
              <span className="kv-label">Ledger entry</span>
              <span className="kv-value mono">{run.ledger_txn_id ?? "not posted"}</span>
            </div>
            <div className="kv kv-stacked">
              <span className="kv-label">Trace</span>
              <span className="kv-value mono">{run.trace_id}</span>
            </div>
            <div className="kv">
              <span className="kv-label">Approvals</span>
              <span className="kv-value">
                {approvals.length === 0 ? (
                  <span className="muted small">none yet</span>
                ) : (
                  <span className="chips">
                    {approvals.map((approval) => (
                      <span className="chip" key={`${approval.approver_id}-${approval.created_at}`}>
                        {approval.approver_id}
                      </span>
                    ))}
                  </span>
                )}
              </span>
            </div>
          </section>
        </aside>
      </div>
    </main>
  );
}
