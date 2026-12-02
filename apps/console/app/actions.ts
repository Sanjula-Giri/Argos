"use server";

import { revalidatePath } from "next/cache";
import { cookies } from "next/headers";
import { redirect } from "next/navigation";

import { BACKEND_URL, ApiError } from "@/lib/api";

async function tokenOrThrow(): Promise<string> {
  const store = await cookies();
  const token = store.get("argos_token")?.value;
  if (!token) throw new ApiError("not signed in", 401);
  return token;
}

async function backend(path: string, init: RequestInit): Promise<Response> {
  const token = await tokenOrThrow();
  return fetch(`${BACKEND_URL}${path}`, {
    ...init,
    headers: { ...(init.headers ?? {}), Authorization: `Bearer ${token}` },
    cache: "no-store",
  });
}

export async function login(formData: FormData): Promise<void> {
  const role = String(formData.get("role") ?? "approver");
  const response = await fetch(`${BACKEND_URL}/auth/dev-token`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ role, sub: `dev-${role}`, name: `Dev ${role}` }),
    cache: "no-store",
  });
  if (!response.ok) {
    redirect("/login?error=sign-in+failed");
  }
  const body = (await response.json()) as { token: string };
  const store = await cookies();
  store.set("argos_token", body.token, {
    httpOnly: true,
    sameSite: "lax",
    path: "/",
    maxAge: 60 * 60 * 8,
  });
  redirect("/runs");
}

export async function logout(): Promise<void> {
  const store = await cookies();
  store.delete("argos_token");
  redirect("/login");
}

export async function uploadInvoice(formData: FormData): Promise<void> {
  const file = formData.get("invoice");
  if (!(file instanceof File) || file.size === 0) {
    redirect("/runs?error=Choose+an+invoice+file");
  }
  const payload = new FormData();
  payload.set("file", file, file.name);
  let runId: string;
  try {
    const response = await backend("/runs", { method: "POST", body: payload });
    if (!response.ok) {
      const body = await response.json().catch(() => ({ detail: "upload failed" }));
      const detail = typeof body.detail === "string" ? body.detail : JSON.stringify(body.detail);
      redirect(`/runs?error=${encodeURIComponent(detail)}`);
    }
    const run = (await response.json()) as { id: string };
    runId = run.id;
  } catch (error) {
    if (error instanceof ApiError && error.status === 401) redirect("/login");
    throw error;
  }
  revalidatePath("/runs");
  redirect(`/runs/${runId}`);
}

export async function approveRun(formData: FormData): Promise<void> {
  const runId = String(formData.get("run_id") ?? "");
  const response = await backend(`/runs/${runId}/approve`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ note: String(formData.get("note") ?? "") }),
  });
  if (!response.ok) {
    const body = await response.json().catch(() => ({ detail: "approval failed" }));
    const detail = body.detail;
    const message =
      typeof detail === "string"
        ? detail
        : (detail?.message ?? JSON.stringify(detail ?? "approval failed"));
    redirect(`/runs/${runId}?error=${encodeURIComponent(message)}`);
  }
  revalidatePath(`/runs/${runId}`);
  redirect(`/runs/${runId}`);
}

export async function rejectRun(formData: FormData): Promise<void> {
  const runId = String(formData.get("run_id") ?? "");
  await backend(`/runs/${runId}/reject`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ note: String(formData.get("note") ?? "") }),
  });
  revalidatePath(`/runs/${runId}`);
  redirect(`/runs/${runId}`);
}

export async function setControlState(formData: FormData): Promise<void> {
  const mode = String(formData.get("mode") ?? "normal");
  const response = await backend("/state", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ mode, reason: String(formData.get("reason") ?? `set to ${mode} from console`) }),
  });
  if (!response.ok) {
    const body = await response.json().catch(() => ({ detail: "state change failed" }));
    redirect(`/runs?error=${encodeURIComponent(String(body.detail))}`);
  }
  revalidatePath("/runs");
  redirect("/runs");
}
