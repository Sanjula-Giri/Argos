"""The Argos agent graph.

Nodes run in order and each one is recorded as a run step:

    ingest -> extract -> match_vendor -> policy_check -> propose

The agent can only *propose*. Posting to the ledger is a separate, human-only
call in ``main.approve_run``. Phase 3 replaces each node with a LangGraph node
while keeping this module's contract.
"""

from __future__ import annotations

import time
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any

from apps.backend.extract import Extraction, extract_invoice
from argos_core import clients
from argos_core.auth import issue_token


class PolicyDenied(Exception):
    def __init__(self, reasons: list[str], policy_ids: list[str]) -> None:
        super().__init__("; ".join(reasons) or "denied")
        self.reasons = reasons
        self.policy_ids = policy_ids


class PolicyUnavailable(Exception):
    pass


@dataclass
class RunState:
    run_id: str
    filename: str
    text: str
    trace_id: str
    invoice: Extraction
    vendor: dict[str, Any] | None = None
    proposal: dict[str, Any] | None = None
    warnings: list[str] = field(default_factory=list)
    steps: list[dict[str, Any]] = field(default_factory=list)


StepRecorder = Callable[[str, str, str, int], None]


def agent_token() -> str:
    return issue_token("argos-backend", "agent", "argos-agent")


def check_policy(
    action: str, resource: dict[str, Any], context: dict[str, Any], run_id: str
) -> dict[str, Any]:
    try:
        response = clients.post(
            "policy",
            "/decision",
            {"action": action, "resource": resource, "context": context, "run_id": run_id},
            token=agent_token(),
        )
    except clients.ServiceUnavailable as exc:
        raise PolicyUnavailable(str(exc)) from exc
    if response.status_code != 200:
        raise PolicyUnavailable(f"policy-service returned {response.status_code}")
    return response.json()


def _record(
    state: RunState,
    recorder: StepRecorder | None,
    node: str,
    status: str,
    detail: str,
    started: float,
) -> None:
    elapsed = int((time.perf_counter() - started) * 1000)
    state.steps.append(
        {
            "node": node,
            "status": status,
            "detail": detail,
            "created_at": datetime.now(UTC).isoformat(),
            "duration_ms": elapsed,
        }
    )
    if recorder is not None:
        recorder(node, status, detail, elapsed)


def match_vendor(name: str | None, vendors: list[dict[str, Any]]) -> dict[str, Any] | None:
    if not name:
        return None
    needle = name.casefold().strip()
    for vendor in vendors:
        names = [
            vendor["name"],
            *(a.strip() for a in vendor.get("aliases", "").split(",") if a.strip()),
        ]
        for candidate in names:
            candidate_key = candidate.casefold()
            if candidate_key and (candidate_key in needle or needle in candidate_key):
                return vendor
    return None


def fetch_vendors() -> list[dict[str, Any]]:
    from apps.backend import store

    rows = store.db.query("SELECT * FROM vendors ORDER BY name")
    return [dict(row) for row in rows]


def execute(
    text: str, filename: str, run_id: str, trace_id: str, recorder: StepRecorder | None = None
) -> RunState:
    state = RunState(
        run_id=run_id,
        filename=filename,
        text=text,
        trace_id=trace_id,
        invoice=Extraction(),
    )

    started = time.perf_counter()
    if not text.strip():
        state.warnings.append("empty_document")
        _record(state, recorder, "ingest", "error", "empty document", started)
        raise ValueError("empty document")
    _record(state, recorder, "ingest", "ok", f"{len(text)} characters", started)

    started = time.perf_counter()
    state.invoice = extract_invoice(text)
    detail = f"amount_cents={state.invoice.amount_cents} vendor={state.invoice.vendor!r}"
    _record(state, recorder, "extract", "ok", detail, started)

    started = time.perf_counter()
    vendors = fetch_vendors()
    state.vendor = match_vendor(state.invoice.vendor, vendors)
    state.warnings.extend(state.invoice.warnings)
    if state.vendor is None:
        state.warnings.append("vendor_unknown")
    _record(
        state,
        recorder,
        "match_vendor",
        "ok" if state.vendor else "review",
        state.vendor["name"] if state.vendor else "no vendor match",
        started,
    )

    started = time.perf_counter()
    amount_cents = state.invoice.amount_cents or 0
    try:
        decision = check_policy(
            "ledger:propose",
            {
                "type": "invoice",
                "invoice_number": state.invoice.invoice_number,
                "amount_cents": amount_cents,
            },
            {"run_id": run_id, "vendor_known": state.vendor is not None},
            run_id,
        )
    except PolicyUnavailable as exc:
        _record(state, recorder, "policy_check", "error", str(exc), started)
        raise
    state.proposal = None
    if decision["decision"] != "allow":
        _record(state, recorder, "policy_check", "denied", "; ".join(decision["reasons"]), started)
        raise PolicyDenied(decision["reasons"], decision["matched"])
    _record(state, recorder, "policy_check", "allowed", ",".join(decision["matched"]), started)

    started = time.perf_counter()
    state.proposal = {
        "amount_cents": amount_cents,
        "currency": state.invoice.currency,
        "vendor_id": state.vendor["id"] if state.vendor else None,
        "vendor_name": state.vendor["name"] if state.vendor else state.invoice.vendor,
        "debit_account": state.vendor["expense_account"] if state.vendor else "6100",
        "credit_account": "2000",
        "description": f"Invoice {state.invoice.invoice_number or run_id}"
        + (f" from {state.vendor['name']}" if state.vendor else ""),
        "requires_review": bool(state.warnings),
        "warnings": sorted(set(state.warnings)),
        "invoice_number": state.invoice.invoice_number,
        "invoice_date": state.invoice.invoice_date,
        "policy_decision": {
            "id": decision["id"],
            "matched": decision["matched"],
            "inputs_hash": decision["inputs_hash"],
        },
    }
    _record(state, recorder, "propose", "ok", f"proposed {amount_cents} cents", started)
    return state


__all__ = [
    "Extraction",
    "PolicyDenied",
    "PolicyUnavailable",
    "RunState",
    "agent_token",
    "check_policy",
    "execute",
    "match_vendor",
]
