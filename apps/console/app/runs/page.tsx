import Link from "next/link";

import { logout, setControlState, uploadInvoice } from "@/app/actions";
import { ControlState, Run, currentRole, getJson, money } from "@/lib/api";

export const dynamic = "force-dynamic";

function ControlPanel({ state, role }: { state: ControlState | null; role: string | null }) {
  const mode = state?.mode ?? "unknown";
  return (
    <section className="card">
      <div className="row" style={{ justifyContent: "space-between" }}>
        <h2>Kill switch</h2>
        <span className={`badge badge-${mode}`}>{mode}</span>
      </div>
      <p className="muted">
        {state
          ? `Set to ${state.mode} by ${state.updated_by} at ${new Date(state.updated_at).toLocaleString()}.`
          : "Control plane unreachable - Argos fails closed: no actions are allowed."}
      </p>
      {role === "admin" ? (
        <div className="row">
          <form action={setControlState} className="row">
            <input type="hidden" name="mode" value="normal" />
            <button type="submit" disabled={mode === "normal"}>
              Resume
            </button>
          </form>
          <form action={setControlState} className="row">
            <input type="hidden" name="mode" value="watch" />
            <button type="submit" disabled={mode === "watch"}>
              Watch
            </button>
          </form>
          <form action={setControlState} className="row">
            <input type="hidden" name="mode" value="freeze" />
            <input name="reason" placeholder="Reason (audited)" required minLength={3} />
            <button className="danger" type="submit" disabled={mode === "freeze"}>
              Freeze all agent actions
            </button>
          </form>
        </div>
      ) : (
        <p className="muted">Only an admin can change the kill switch.</p>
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
      <div className="topbar">
        <span className="wordmark">Argos</span>
        <div className="row">
          <span className="muted">Signed in as {role ?? "unknown"}</span>
          <form action={logout}>
            <button type="submit">Sign out</button>
          </form>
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
        <h2>Upload an invoice</h2>
        <p className="muted">UTF-8 text or CSV up to 2 MiB. The agent proposes; a human posts.</p>
        <form action={uploadInvoice} className="row">
          <input type="file" name="invoice" accept=".txt,.csv,.json,.eml" required />
          <button className="primary" type="submit">
            Run the agent
          </button>
        </form>
      </section>

      <section className="card">
        <h2>Runs</h2>
        {runs.length === 0 ? (
          <p className="empty">No invoices yet. Upload one to see the agent propose a payment.</p>
        ) : (
          <table>
            <thead>
              <tr>
                <th>Created</th>
                <th>Vendor</th>
                <th>Invoice</th>
                <th>Amount</th>
                <th>Status</th>
                <th>Ledger</th>
              </tr>
            </thead>
            <tbody>
              {runs.map((run) => (
                <tr key={run.id}>
                  <td className="mono">
                    <Link href={`/runs/${run.id}`}>{new Date(run.created_at).toLocaleString()}</Link>
                  </td>
                  <td>{run.proposal?.vendor_name ?? run.invoice.vendor ?? "unknown"}</td>
                  <td className="mono">{run.invoice.invoice_number ?? "—"}</td>
                  <td className="mono">{money(run.proposal?.amount_cents, run.proposal?.currency)}</td>
                  <td>
                    <span className={`badge badge-${run.status}`}>{run.status.replace("_", " ")}</span>
                  </td>
                  <td className="mono">{run.ledger_txn_id ?? "—"}</td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </section>
    </main>
  );
}
