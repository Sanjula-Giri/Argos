import { cookies } from "next/headers";

export const BACKEND_URL = process.env.ARGOS_BACKEND_URL ?? "http://127.0.0.1:8001";

export type Role = "clerk" | "approver" | "admin" | "auditor";

export interface RunStep {
  seq: number;
  node: string;
  status: string;
  detail: string;
  created_at: string;
  duration_ms: number;
}

export interface Proposal {
  amount_cents: number;
  currency: string;
  vendor_name: string | null;
  debit_account: string;
  credit_account: string;
  description: string;
  requires_review: boolean;
  warnings: string[];
  invoice_number: string | null;
}

export interface Approval {
  approver_id: string;
  created_at: string;
}

export interface Run {
  id: string;
  created_at: string;
  status: string;
  filename: string;
  trace_id: string;
  invoice: {
    vendor: string | null;
    invoice_number: string | null;
    invoice_date: string | null;
    amount_cents: number | null;
    currency: string;
    warnings: string[];
  };
  proposal: Proposal | null;
  ledger_txn_id: string | null;
  error: string | null;
  steps?: RunStep[];
  approvals?: Approval[];
}

export interface ControlState {
  mode: "normal" | "watch" | "freeze";
  reason: string;
  updated_by: string;
  updated_at: string;
}

export class ApiError extends Error {
  constructor(
    message: string,
    readonly status: number,
  ) {
    super(message);
  }
}

export async function authToken(): Promise<string | null> {
  const store = await cookies();
  return store.get("argos_token")?.value ?? null;
}

/** Read the role claim for display only; every authorisation decision is server-side. */
export async function currentRole(): Promise<string | null> {
  const token = await authToken();
  if (!token) return null;
  try {
    const payload = token.split(".")[1];
    const json = Buffer.from(payload.replace(/-/g, "+").replace(/_/g, "/"), "base64").toString("utf8");
    return (JSON.parse(json) as { role?: string }).role ?? null;
  } catch {
    return null;
  }
}

async function request(path: string, init: RequestInit = {}): Promise<Response> {
  const token = await authToken();
  if (!token) {
    throw new ApiError("not signed in", 401);
  }
  const response = await fetch(`${BACKEND_URL}${path}`, {
    ...init,
    headers: { ...(init.headers ?? {}), Authorization: `Bearer ${token}` },
    cache: "no-store",
  });
  if (!response.ok) {
    let message = `backend returned ${response.status}`;
    try {
      const body = await response.json();
      message = typeof body.detail === "string" ? body.detail : JSON.stringify(body.detail ?? body);
    } catch {
      // keep the status message
    }
    throw new ApiError(message, response.status);
  }
  return response;
}

export async function getJson<T>(path: string): Promise<T> {
  const response = await request(path);
  return (await response.json()) as T;
}

export async function postJson<T>(path: string, body: unknown): Promise<T> {
  const response = await request(path, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
  return (await response.json()) as T;
}

export function money(cents: number | null | undefined, currency = "INR"): string {
  if (cents === null || cents === undefined) return "—";
  return new Intl.NumberFormat("en-IN", { style: "currency", currency }).format(cents / 100);
}
