import { login } from "@/app/actions";

const ROLES = [
  { value: "clerk", label: "Clerk - upload invoices" },
  { value: "approver", label: "Approver - review and post" },
  { value: "admin", label: "Admin - kill switch" },
  { value: "auditor", label: "Auditor - read the audit trail" },
];

export default async function LoginPage({
  searchParams,
}: {
  searchParams: Promise<{ error?: string }>;
}) {
  const { error } = await searchParams;

  return (
    <main className="auth">
      <div className="auth-inner">
        <div className="card">
          <h1>Sign in to Argos</h1>
          <p className="muted small">
            Choose the role you are working as. The role decides what you can see and do; the backend
            re-checks every action against it.
          </p>
          {error ? <div className="banner banner-error">{error}</div> : null}
          <form action={login} className="stack">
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
        <p className="auth-foot">Development sign-in. Phase 2 replaces this screen with Keycloak.</p>
      </div>
    </main>
  );
}
