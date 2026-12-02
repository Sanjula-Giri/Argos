import Link from "next/link";

import { setControlState, uploadInvoice } from "@/app/actions";
import { ControlState, Run, currentRole, getJson, money } from "@/lib/api";

export const dynamic = "force-dynamic";

function ControlPanel({ state, role }: { state: ControlState | null; role: string | null }) {
  const mode = state?.mode ?? "unknown";
  return (
    <section className={`strip strip-${mode}`}>
      <div className="strip-text">
        <h2>
          Kill switch
          <span className={`badge badge-${mode}`}>{mode}</span>
        </h2>
        <p className="muted small">
          {state
            ? `Set to ${state.mode} by ${state.updated_by} at ${new Date(state.updated_at).toLocaleString()}.`
            : "Control plane unreachable - Argos fails closed: no actions are allowed."}
        </p>
      </div>
      {role === "admin" ? (
        <div className="row">
          <form action={setControlState}>
            <input type="hidden" name="mode" value="normal" />
            <button type="submit" disabled={mode === "normal"}>
              Resume
            </button>
          </form>
          <form action={setControlState}>
            <input type="hidden" name="mode" value="watch" />
            <button type="submit" disabled={mode === "watch"}>
              Watch
            </button>
          </form>
          <form action={setControlState} className="row">
            <input name="reason" placeholder="Reason (audited)" required minLength={3} />
            <input type="hidden" name="mode" value="freeze" />
            <button className="danger" type="submit" disabled={mode === "freeze"}>
              Freeze all actions
            </button>
          </form>
        </div>
      ) : (
        <p className="muted small">Only an admin can change this.</p>
      )}
    </section>
  );
}

export default async function RunsPage({
  searchParams,
}: {
  searchParams: Promise<{ error?: string }>;
}) {
  const { error } = await searchParams;
  const [role, runs, state] = await Promise.all([
    currentRole(),
    getJson<Run[]>("/runs").catch(() => [] as Run[]),
    getJson<ControlState>("/state").catch(() => null),
  ]);

  return (
    <main className="shell">
      <div className="page-head">
        <div>
          <p className="eyebrow">Queue</p>
          <h1 className="page-title">Invoices</h1>
          <p className="page-sub">
            Every upload becomes a proposal. Nothing reaches the ledger until an approver posts it.
          </p>
        </div>
      </div>

      {error ? <div className="banner banner-error">{error}</div> : null}
      {state?.mode === "freeze" ? (
        <div className="banner banner-freeze">
          Argos is frozen. Uploads and ledger postings are blocked until an admin resumes.
        </div>
      ) : null}

      <ControlPanel state={state} role={role} />

      <section className="card">
        <div className="card-head">
          <h2>Upload an invoice</h2>
          <span className="muted small">.txt .csv .json .eml &middot; up to 2 MiB</span>
        </div>
        <form action={uploadInvoice} className="dropzone">
          <input
            type="file"
            name="invoice"
            accept=".txt,.csv,.json,.eml"
            required
            aria-label="Invoice file"
          />
          <button className="primary" type="submit">
            Run the agent
          </button>
        </form>
      </section>

      <section className="card">
        <div className="card-head">
          <h2>Recent runs</h2>
          <span className="muted small">
            {runs.length} {runs.length === 1 ? "run" : "runs"}
          </span>
        </div>
        {runs.length === 0 ? (
          <div className="empty">
            <strong>No invoices yet</strong>
            <span>Upload a file above and the agent will propose a payment entry for review.</span>
          </div>
        ) : (
          <div className="table-wrap">
            <table className="queue">
              <thead>
                <tr>
                  <th>Invoice</th>
                  <th>Vendor</th>
                  <th className="num">Amount</th>
                  <th>Status</th>
                  <th>Ledger</th>
                  <th>Created</th>
                </tr>
              </thead>
              <tbody>
                {runs.map((run) => (
                  <tr key={run.id}>
                    <td>
                      <Link href={`/runs/${run.id}`} className="mono cell-invoice">
                        {run.invoice.invoice_number ?? run.filename}
                      </Link>
                      <span className="cell-sub muted">
                        {run.proposal?.vendor_name ?? run.invoice.vendor ?? "unknown"}
                      </span>
                    </td>
                    <td className="cell-strong">
                      {run.proposal?.vendor_name ?? run.invoice.vendor ?? "unknown"}
                    </td>
                    <td className="mono num">
                      {money(run.proposal?.amount_cents, run.proposal?.currency)}
                    </td>
                    <td>
                      <span className={`badge badge-${run.status}`}>
                        {run.status.replace("_", " ")}
                      </span>
                    </td>
                    <td className="mono muted">{run.ledger_txn_id ?? "—"}</td>
                    <td className="muted small">{new Date(run.created_at).toLocaleString()}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>
    </main>
  );
}
