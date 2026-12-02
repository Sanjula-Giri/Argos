import type { Metadata } from "next";
import type { ReactNode } from "react";

import { logout } from "@/app/actions";
import { authToken, currentRole } from "@/lib/api";

import "./globals.css";

export const metadata: Metadata = {
  title: "Argos - governed accounts payable",
  description: "Invoice intake with policy checks, human approval and a tamper-proof audit trail.",
};

export default async function RootLayout({ children }: { children: ReactNode }) {
  const [token, role] = await Promise.all([authToken(), currentRole()]);

  return (
    <html lang="en">
      <body>
        <header className="appbar">
          <div className="appbar-inner">
            <div className="brand">
              <span className="brand-mark" aria-hidden="true">
                A
              </span>
              <span className="brand-text">
                <span className="wordmark">Argos</span>
                <span className="brand-sub">Governed accounts payable</span>
              </span>
            </div>
            {token ? (
              <div className="session">
                <span className="role-chip">
                  <span className="role-dot" aria-hidden="true" />
                  <span>
                    <span className="session-label">Signed in as </span>
                    <strong>{role ?? "unknown"}</strong>
                  </span>
                </span>
                <form action={logout}>
                  <button className="ghost" type="submit">
                    Sign out
                  </button>
                </form>
              </div>
            ) : null}
          </div>
        </header>
        {children}
      </body>
    </html>
  );
}
