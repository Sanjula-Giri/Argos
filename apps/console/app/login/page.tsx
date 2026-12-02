import { login } from "@/app/actions";
import { BACKEND_URL } from "@/lib/api";

const ROLES = [
  { value: "clerk", label: "Clerk - upload invoices" },
  { value: "approver", label: "Approver - review and post" },
  { value: "admin", label: "Admin - kill switch" },
  { value: "auditor", label: "Auditor - read the audit trail" },
];

export default function LoginPage() {
  return (
    <main className="shell">
      <div className="topbar">
        <span className="wordmark">Argos</span>
        <span className="muted">Governed accounts payable</span>
      </div>
      <div className="card">
        <h2>Sign in</h2>
        <p className="muted">
          Development sign-in issues a token from the local backend at <span className="mono">{BACKEND_URL}</span>.
          Phase 2 replaces this with Keycloak.
        </p>
        <form action={login} className="row">
          <label>
            Role
            <select name="role" defaultValue="approver">
              {ROLES.map((role) => (
                <option key={role.value} value={role.value}>
                  {role.label}
                </option>
              ))}
            </select>
          </label>
          <button className="primary" type="submit">
            Continue
          </button>
        </form>
      </div>
    </main>
  );
}
