"""argos-backend: the AP agent service and the only route to the ledger.

Endpoints:
  POST /runs                  upload an invoice, run the agent, get a proposal
  POST /runs/{id}/approve     human approval -> policy -> ledger -> audit
  POST /runs/{id}/reject      human rejection -> audit
  GET  /runs, /runs/{id}      run list and detail
  GET  /vendors               vendor master
  POST /auth/dev-token        development identity (disabled with ARGOS_DEV_AUTH=0)
"""

from __future__ import annotations

import json
import os
from contextlib import asynccontextmanager
from datetime import UTC, datetime
from pathlib import Path
from typing import Annotated, Any

from fastapi import Body, Depends, FastAPI, File, Header, HTTPException, Query, UploadFile, status
from pydantic import BaseModel, Field

from apps.backend import graph, store
from argos_core import clients
from argos_core.auth import ROLES, Principal, issue_token, require, service_token
from argos_core.ids import new_id

MAX_UPLOAD_BYTES = 2 * 1024 * 1024
ALLOWED_SUFFIXES = {".txt", ".csv", ".json", ".eml"}
DEV_AUTH = os.environ.get("ARGOS_DEV_AUTH", "1") == "1"
POSITIVE_STATUSES = {"proposed", "needs_review"}


@asynccontextmanager
async def lifespan(_: FastAPI):
    store.init_db(store.db)
    yield


app = FastAPI(title="argos-backend", version="0.1.0", lifespan=lifespan)
UserDep = Annotated[Principal, Depends(require())]
ApproverDep = Annotated[Principal, Depends(require("approver", "admin"))]
HeaderDep = Annotated[str | None, Header()]


# --------------------------------------------------------------------------- helpers


def _bearer_token(authorization: str | None) -> str:
    if not authorization or not authorization.lower().startswith("bearer "):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "missing bearer token")
    return authorization.split(" ", 1)[1].strip()


def control_mode() -> str:
    """Read the kill switch; any failure is treated as 'freeze' (fail closed)."""
    try:
        response = clients.get("control", "/state", token=service_token())
    except clients.ServiceUnavailable as exc:
        raise HTTPException(
            status.HTTP_503_SERVICE_UNAVAILABLE, f"control plane unreachable: {exc}"
        ) from exc
    if response.status_code != 200:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "control plane unavailable")
    return str(response.json()["mode"])


def require_not_frozen() -> str:
    mode = control_mode()
    if mode == "freeze":
        raise HTTPException(status.HTTP_423_LOCKED, "Argos is frozen by the control plane")
    return mode


def audit(
    action: str,
    resource: dict[str, Any],
    *,
    decision: str,
    run_id: str | None = None,
    trace_id: str | None = None,
    payload: dict[str, Any] | None = None,
) -> dict[str, Any] | None:
    try:
        response = clients.post(
            "audit",
            "/records",
            {
                "action": action,
                "resource": resource,
                "decision": decision,
                "run_id": run_id,
                "trace_id": trace_id,
                "payload": payload or {},
            },
            token=service_token(),
        )
    except clients.ServiceUnavailable:
        return None
    if response.status_code != 201:
        return None
    return response.json()


def _row_run(row: Any) -> dict[str, Any]:
    return {
        "id": row["id"],
        "created_at": row["created_at"],
        "updated_at": row["updated_at"],
        "status": row["status"],
        "filename": row["filename"],
        "trace_id": row["trace_id"],
        "invoice": json.loads(row["invoice"]),
        "proposal": json.loads(row["proposal"]) if row["proposal"] else None,
        "vendor_id": row["vendor_id"],
        "ledger_txn_id": row["ledger_txn_id"],
        "error": row["error"],
    }


def load_run(run_id: str) -> dict[str, Any]:
    row = store.db.one("SELECT * FROM runs WHERE id = ?", (run_id,))
    if row is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "run not found")
    run = _row_run(row)
    run["steps"] = [
        dict(step)
        for step in store.db.query(
            "SELECT * FROM run_steps WHERE run_id = ? ORDER BY seq", (run_id,)
        )
    ]
    run["approvals"] = [
        dict(a)
        for a in store.db.query(
            "SELECT * FROM approvals WHERE run_id = ? ORDER BY created_at", (run_id,)
        )
    ]
    run["decisions"] = [
        {**dict(d), "policy_ids": json.loads(d["policy_ids"]), "reasons": json.loads(d["reasons"])}
        for d in store.db.query(
            "SELECT * FROM decisions WHERE run_id = ? ORDER BY created_at", (run_id,)
        )
    ]
    return run


def set_run_status(run_id: str, run_status: str, **fields: Any) -> None:
    assignments = ", ".join(["status = ?", "updated_at = ?", *(f"{key} = ?" for key in fields)])
    params: list[Any] = [run_status, datetime.now(UTC).isoformat(), *fields.values(), run_id]
    store.db.execute(f"UPDATE runs SET {assignments} WHERE id = ?", tuple(params))


# --------------------------------------------------------------------------- models


class ApproveRequest(BaseModel):
    note: str = Field(default="", max_length=500)


class DevTokenRequest(BaseModel):
    role: str = Field(default="approver")
    sub: str = Field(default="dev-user", max_length=80)
    name: str = Field(default="", max_length=80)


class VendorRequest(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    aliases: str = Field(default="", max_length=200)
    expense_account: str = Field(default="6100", max_length=16)
    bank_account: str = Field(default="", max_length=64)


# --------------------------------------------------------------------------- routes


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok", "service": "argos-backend"}


@app.post("/auth/dev-token")
def dev_token(request: DevTokenRequest) -> dict[str, str]:
    if not DEV_AUTH:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "development auth is disabled")
    if request.role not in ROLES or request.role in {"service", "agent"}:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "role not available for login")
    token = issue_token(request.sub, request.role, request.name or request.sub)
    return {"token": token, "role": request.role, "sub": request.sub}


@app.get("/state")
def state(_: UserDep) -> dict[str, Any]:
    try:
        response = clients.get("control", "/state", token=service_token())
    except clients.ServiceUnavailable as exc:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, str(exc)) from exc
    if response.status_code != 200:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "control plane unavailable")
    return dict(response.json())


@app.get("/vendors")
def list_vendors(_: UserDep) -> list[dict[str, Any]]:
    return [dict(row) for row in store.db.query("SELECT * FROM vendors ORDER BY name")]


@app.post("/vendors", status_code=status.HTTP_201_CREATED)
def upsert_vendor(
    request: VendorRequest, _: Annotated[Principal, Depends(require("admin"))]
) -> dict[str, Any]:
    vendor_id = new_id("vnd")
    store.db.execute(
        "INSERT INTO vendors (id, name, aliases, expense_account, bank_account, created_at)"
        " VALUES (?, ?, ?, ?, ?, ?)",
        (
            vendor_id,
            request.name,
            request.aliases,
            request.expense_account,
            request.bank_account,
            datetime.now(UTC).isoformat(),
        ),
    )
    row = store.db.one("SELECT * FROM vendors WHERE id = ?", (vendor_id,))
    assert row is not None
    return dict(row)


@app.get("/runs")
def list_runs(_: UserDep, limit: Annotated[int, Query(ge=1, le=200)] = 50) -> list[dict[str, Any]]:
    rows = store.db.query("SELECT * FROM runs ORDER BY created_at DESC LIMIT ?", (limit,))
    return [_row_run(row) for row in rows]


@app.get("/runs/{run_id}")
def get_run(run_id: str, _: UserDep) -> dict[str, Any]:
    return load_run(run_id)


@app.post("/runs", status_code=status.HTTP_201_CREATED)
async def create_run(principal: UserDep, file: Annotated[UploadFile, File()]) -> dict[str, Any]:
    require_not_frozen()
    filename = Path(file.filename or "invoice.txt").name
    suffix = Path(filename).suffix.lower()
    if suffix not in ALLOWED_SUFFIXES:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_ENTITY,
            f"unsupported file type {suffix or '(none)'}; allowed: {sorted(ALLOWED_SUFFIXES)}",
        )
    raw = await file.read(MAX_UPLOAD_BYTES + 1)
    if len(raw) > MAX_UPLOAD_BYTES:
        raise HTTPException(status.HTTP_413_REQUEST_ENTITY_TOO_LARGE, "upload exceeds 2 MiB")
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_ENTITY, "invoice must be UTF-8 text"
        ) from exc

    run_id = new_id("run")
    trace_id = new_id("trace")
    now = datetime.now(UTC).isoformat()
    store.db.execute(
        "INSERT INTO runs (id, created_at, updated_at, status, filename, trace_id, invoice,"
        " proposal, vendor_id, ledger_txn_id, error)"
        " VALUES (?, ?, ?, 'proposed', ?, ?, '{}', NULL, NULL, NULL, NULL)",
        (run_id, now, now, filename, trace_id),
    )
    graph_steps: list[str] = []

    def recorder(node: str, step_status: str, detail: str, duration_ms: int) -> None:
        seq = len(graph_steps) + 1
        graph_steps.append(node)
        store.db.execute(
            "INSERT INTO run_steps (run_id, seq, node, status, detail, created_at, duration_ms)"
            " VALUES (?, ?, ?, ?, ?, ?, ?)",
            (
                run_id,
                seq,
                node,
                step_status,
                detail[:500],
                datetime.now(UTC).isoformat(),
                duration_ms,
            ),
        )

    try:
        state = graph.execute(text, filename, run_id, trace_id, recorder)
    except graph.PolicyDenied as exc:
        set_run_status(run_id, "needs_review", error=str(exc))
        audit(
            "agent.propose",
            {"type": "invoice", "filename": filename},
            decision="denied",
            run_id=run_id,
            trace_id=trace_id,
            payload={"reasons": exc.reasons, "policies": exc.policy_ids, "actor": principal.sub},
        )
        raise HTTPException(
            status.HTTP_403_FORBIDDEN, {"message": str(exc), "policies": exc.policy_ids}
        ) from exc
    except (graph.PolicyUnavailable, ValueError) as exc:
        set_run_status(run_id, "failed", error=str(exc))
        raise HTTPException(
            status.HTTP_503_SERVICE_UNAVAILABLE, f"agent run failed: {exc}"
        ) from exc

    invoice = {
        "vendor": state.invoice.vendor,
        "invoice_number": state.invoice.invoice_number,
        "invoice_date": state.invoice.invoice_date,
        "due_date": state.invoice.due_date,
        "amount_cents": state.invoice.amount_cents,
        "currency": state.invoice.currency,
        "warnings": sorted(set(state.warnings)),
    }
    run_status = (
        "needs_review" if state.proposal and state.proposal["requires_review"] else "proposed"
    )
    set_run_status(
        run_id,
        run_status,
        invoice=json.dumps(invoice, sort_keys=True),
        proposal=json.dumps(state.proposal, sort_keys=True),
        vendor_id=state.vendor["id"] if state.vendor else None,
    )
    audit(
        "agent.propose",
        {
            "type": "invoice",
            "invoice_number": state.invoice.invoice_number,
            "amount_cents": state.invoice.amount_cents,
        },
        decision="proposed",
        run_id=run_id,
        trace_id=trace_id,
        payload={"warnings": sorted(set(state.warnings)), "actor": principal.sub},
    )
    return load_run(run_id)


@app.post("/runs/{run_id}/approve")
def approve_run(
    run_id: str,
    principal: ApproverDep,
    authorization: HeaderDep = None,
    request: ApproveRequest | None = Body(default=None),
) -> dict[str, Any]:
    token = _bearer_token(authorization)
    mode = require_not_frozen()
    run = load_run(run_id)
    if run["status"] not in POSITIVE_STATUSES:
        raise HTTPException(
            status.HTTP_409_CONFLICT, f"run is {run['status']}, not awaiting approval"
        )
    proposal = run["proposal"] or {}
    amount_cents = int(proposal.get("amount_cents") or 0)
    if amount_cents <= 0:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "proposal has no amount to post")

    store.db.execute(
        "INSERT OR IGNORE INTO approvals (id, run_id, approver_id, created_at) VALUES (?, ?, ?, ?)",
        (new_id("apr"), run_id, principal.sub, datetime.now(UTC).isoformat()),
    )
    approver_count = len(
        store.db.query("SELECT DISTINCT approver_id FROM approvals WHERE run_id = ?", (run_id,))
    )

    resource = {
        "type": "ledger_txn",
        "run_id": run_id,
        "amount_cents": amount_cents,
        "vendor_id": proposal.get("vendor_id"),
    }
    context = {
        "approver_count": approver_count,
        "mode": mode,
        "note": (request.note if request else ""),
    }
    try:
        decision_response = clients.post(
            "policy",
            "/decision",
            {"action": "ledger:post", "resource": resource, "context": context, "run_id": run_id},
            token=token,
        )
    except clients.ServiceUnavailable as exc:
        raise HTTPException(
            status.HTTP_503_SERVICE_UNAVAILABLE, f"policy-service unavailable: {exc}"
        ) from exc
    if decision_response.status_code != 200:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "policy decision failed")
    decision = decision_response.json()

    store.db.execute(
        "INSERT INTO decisions"
        " (id, run_id, action, decision, policy_ids, reasons, inputs_hash, created_at)"
        " VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
        (
            decision["id"],
            run_id,
            "ledger:post",
            decision["decision"],
            json.dumps(decision["matched"]),
            json.dumps(decision["reasons"]),
            decision["inputs_hash"],
            datetime.now(UTC).isoformat(),
        ),
    )

    if decision["decision"] != "allow":
        audit(
            "ledger.post",
            {"type": "ledger_txn", "run_id": run_id, "amount_cents": amount_cents},
            decision="denied",
            run_id=run_id,
            trace_id=run["trace_id"],
            payload={"policies": decision["matched"], "reasons": decision["reasons"]},
        )
        if "large-payments-need-two-approvers" in decision["matched"]:
            raise HTTPException(
                status.HTTP_409_CONFLICT,
                {
                    "message": "payment above 500000 cents requires two distinct approvers",
                    "approver_count": approver_count,
                    "approvers": [row["approver_id"] for row in run["approvals"]],
                },
            )
        raise HTTPException(
            status.HTTP_403_FORBIDDEN,
            {"message": "; ".join(decision["reasons"]), "policies": decision["matched"]},
        )

    lines = [
        {
            "account": proposal["debit_account"],
            "debit_cents": amount_cents,
            "credit_cents": 0,
            "memo": proposal["description"][:200],
        },
        {
            "account": proposal["credit_account"],
            "debit_cents": 0,
            "credit_cents": amount_cents,
            "memo": proposal["description"][:200],
        },
    ]
    try:
        ledger_response = clients.post(
            "ledger",
            "/txns",
            {
                "idempotency_key": f"run:{run_id}",
                "description": proposal["description"][:300],
                "currency": proposal.get("currency", "INR"),
                "run_id": run_id,
                "lines": lines,
            },
            token=token,
        )
    except clients.ServiceUnavailable as exc:
        raise HTTPException(
            status.HTTP_503_SERVICE_UNAVAILABLE, f"ledger unavailable: {exc}"
        ) from exc
    if ledger_response.status_code not in (200, 201):
        raise HTTPException(
            status.HTTP_502_BAD_GATEWAY,
            f"ledger rejected the transaction: {ledger_response.text[:300]}",
        )
    txn = ledger_response.json()
    set_run_status(run_id, "posted", ledger_txn_id=txn["id"])
    audit(
        "ledger.post",
        {"type": "ledger_txn", "txn_id": txn["id"], "run_id": run_id, "amount_cents": amount_cents},
        decision="allowed",
        run_id=run_id,
        trace_id=run["trace_id"],
        payload={
            "policy_ids": decision["matched"],
            "inputs_hash": decision["inputs_hash"],
            "approver": principal.sub,
            "approver_count": approver_count,
            "ledger_txn_id": txn["id"],
        },
    )
    return load_run(run_id)


@app.post("/runs/{run_id}/reject")
def reject_run(
    run_id: str,
    principal: ApproverDep,
    request: ApproveRequest | None = Body(default=None),
) -> dict[str, Any]:
    require_not_frozen()
    run = load_run(run_id)
    if run["status"] not in POSITIVE_STATUSES:
        raise HTTPException(
            status.HTTP_409_CONFLICT, f"run is {run['status']}, not awaiting a decision"
        )
    note = request.note if request else ""
    set_run_status(run_id, "rejected", error=note or "rejected")
    audit(
        "agent.reject",
        {"type": "invoice", "run_id": run_id},
        decision="rejected",
        run_id=run_id,
        trace_id=run["trace_id"],
        payload={"actor": principal.sub, "note": note},
    )
    return load_run(run_id)
