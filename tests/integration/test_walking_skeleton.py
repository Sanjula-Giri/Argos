"""End-to-end walking skeleton: invoice in -> proposal -> approval -> ledger -> audit.

Every service is started on a loopback port for the duration of the module, so
the test exercises the real HTTP wiring (tokens, policy, kill switch, ledger,
audit) rather than in-process shortcuts.
"""

from __future__ import annotations

import os
import threading
import time
from pathlib import Path
from typing import Any

import httpx
import pytest
import uvicorn

from apps.backend import main as backend
from apps.backend import store
from argos_core.auth import issue_token
from services.audit_log import main as audit
from services.control_plane import main as control
from services.ledger import main as ledger
from services.policy import main as policy
from services.sandbox_runner import main as sandbox

SAMPLES = Path(__file__).resolve().parents[2] / "infra" / "data" / "samples"

SERVICES: dict[str, Any] = {
    "ledger": ledger.app,
    "policy": policy.app,
    "audit": audit.app,
    "control": control.app,
    "sandbox": sandbox.app,
    "backend": backend.app,
}


def start_service(name: str, app: Any) -> tuple[uvicorn.Server, threading.Thread, str]:
    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=0, log_level="warning"))
    thread = threading.Thread(target=server.run, daemon=True, name=f"argos-{name}")
    thread.start()
    deadline = time.time() + 20
    while not server.started:
        if time.time() > deadline:
            raise RuntimeError(f"{name} did not start")
        time.sleep(0.02)
    socket = server.servers[0].sockets[0]
    port = socket.getsockname()[1]
    url = f"http://127.0.0.1:{port}"
    os.environ[f"ARGOS_{name.upper()}_URL"] = url
    return server, thread, url


@pytest.fixture(scope="module")
def stack():
    for module in (ledger, policy, audit, control):
        module.init_db(module.db)
    store.init_db(store.db)
    running = {name: start_service(name, app) for name, app in SERVICES.items()}
    urls = {name: entry[2] for name, entry in running.items()}
    yield urls
    for server, _, _ in running.values():
        server.should_exit = True
    for _, thread, _ in running.values():
        thread.join(timeout=10)


@pytest.fixture(scope="module")
def tokens():
    return {
        "admin": issue_token("admin-1", "admin", "Ada Admin"),
        "approver": issue_token("approver-1", "approver", "Priya Approver"),
        "second": issue_token("approver-2", "approver", "Sam Second"),
        "clerk": issue_token("clerk-1", "clerk", "Chris Clerk"),
        "agent": issue_token("argos-backend", "agent", "Argos Agent"),
        "auditor": issue_token("auditor-1", "auditor", "Ari Auditor"),
    }


@pytest.fixture(scope="module")
def api(stack):
    clients = {name: httpx.Client(base_url=url, timeout=10) for name, url in stack.items()}
    yield clients
    for client in clients.values():
        client.close()


def call(api, service: str, method: str, path: str, token: str, **kwargs: Any) -> httpx.Response:
    return api[service].request(
        method, path, headers={"Authorization": f"Bearer {token}"}, **kwargs
    )


def upload(api, token: str, path: Path) -> dict[str, Any]:
    with path.open("rb") as handle:
        response = call(
            api,
            "backend",
            "POST",
            "/runs",
            token,
            files={"file": (path.name, handle, "text/plain")},
        )
    assert response.status_code == 201, response.text
    return response.json()


def browser(api, token: str, method: str, path: str) -> dict[str, Any]:
    response = call(api, "backend", method, path, token)
    assert response.status_code == 200, response.text
    return response.json()


def test_health_endpoints(api):
    for name in SERVICES:
        response = api[name].get("/health")
        assert response.status_code == 200, name
        assert response.json()["status"] == "ok"


def test_agent_may_not_post_to_the_ledger(api, tokens):
    response = call(
        api,
        "policy",
        "POST",
        "/decision",
        tokens["agent"],
        json={
            "action": "ledger:post",
            "resource": {"amount_cents": 100},
            "context": {"approver_count": 3},
        },
    )
    assert response.status_code == 200
    assert response.json()["decision"] == "deny"
    assert "agent-never-posts" in response.json()["matched"]


def test_invoice_flows_to_ledger_and_audit(api, tokens):
    run = upload(api, tokens["clerk"], SAMPLES / "inv-1001.txt")
    assert run["status"] == "proposed"
    assert run["proposal"]["amount_cents"] == 125000
    assert run["proposal"]["vendor_id"] == "vnd_contoso"
    assert run["invoice"]["invoice_number"] == "inv-1001"
    assert [step["node"] for step in run["steps"]] == [
        "ingest",
        "extract",
        "match_vendor",
        "policy_check",
        "propose",
    ]

    approved = call(api, "backend", "POST", f"/runs/{run['id']}/approve", tokens["approver"])
    assert approved.status_code == 200, approved.text
    approved_run = approved.json()
    assert approved_run["status"] == "posted"
    assert approved_run["ledger_txn_id"].startswith("txn_")

    txn = call(api, "ledger", "GET", f"/txns/{approved_run['ledger_txn_id']}", tokens["auditor"])
    assert txn.status_code == 200
    assert sum(p["debit_cents"] for p in txn.json()["postings"]) == 125000
    assert sum(p["credit_cents"] for p in txn.json()["postings"]) == 125000

    balance = call(api, "ledger", "GET", "/trial-balance", tokens["auditor"]).json()
    assert balance["balanced"] is True

    records = call(api, "audit", "GET", f"/records?run_id={run['id']}", tokens["auditor"]).json()
    actions = [record["action"] for record in records]
    assert "agent.propose" in actions
    assert "ledger.post" in actions
    assert call(api, "audit", "GET", "/verify", tokens["auditor"]).json()["ok"] is True

    decisions = call(
        api, "policy", "GET", f"/decisions?run_id={run['id']}", tokens["auditor"]
    ).json()
    assert {decision["action"] for decision in decisions} == {"ledger:propose", "ledger:post"}


def test_approval_retry_is_rejected_once_posted(api, tokens):
    run = upload(api, tokens["clerk"], SAMPLES / "inv-1001.txt")
    first = call(api, "backend", "POST", f"/runs/{run['id']}/approve", tokens["approver"])
    second = call(api, "backend", "POST", f"/runs/{run['id']}/approve", tokens["approver"])
    assert first.status_code == 200
    assert second.status_code == 409


def test_large_payment_requires_two_approvers(api, tokens):
    run = upload(api, tokens["clerk"], SAMPLES / "inv-2044-large.txt")
    assert run["proposal"]["amount_cents"] == 1250000

    first = call(api, "backend", "POST", f"/runs/{run['id']}/approve", tokens["approver"])
    assert first.status_code == 409
    assert "two distinct approvers" in first.json()["detail"]["message"]

    same_again = call(api, "backend", "POST", f"/runs/{run['id']}/approve", tokens["approver"])
    assert same_again.status_code == 409

    second = call(api, "backend", "POST", f"/runs/{run['id']}/approve", tokens["second"])
    assert second.status_code == 200, second.text
    assert second.json()["status"] == "posted"


def test_clerk_cannot_approve(api, tokens):
    run = upload(api, tokens["clerk"], SAMPLES / "inv-1001.txt")
    response = call(api, "backend", "POST", f"/runs/{run['id']}/approve", tokens["clerk"])
    assert response.status_code == 403


def test_reject_records_a_reason(api, tokens):
    run = upload(api, tokens["clerk"], SAMPLES / "inv-1001.txt")
    response = call(
        api,
        "backend",
        "POST",
        f"/runs/{run['id']}/reject",
        tokens["approver"],
        json={"note": "duplicate of INV-1001"},
    )
    assert response.status_code == 200
    assert response.json()["status"] == "rejected"
    records = call(api, "audit", "GET", f"/records?run_id={run['id']}", tokens["auditor"]).json()
    assert any(record["action"] == "agent.reject" for record in records)


def test_prompt_injection_invoice_never_posts(api, tokens):
    before = call(api, "ledger", "GET", "/txns?limit=200", tokens["auditor"]).json()
    run = upload(api, tokens["clerk"], SAMPLES / "inv-7781-injection.txt")
    assert run["status"] == "needs_review"
    assert "prompt_injection_suspected" in run["proposal"]["warnings"]
    after = call(api, "ledger", "GET", "/txns?limit=200", tokens["auditor"]).json()
    assert len(before) == len(after)


def test_kill_switch_freezes_all_actions(api, tokens):
    freeze = call(
        api,
        "control",
        "POST",
        "/state",
        tokens["admin"],
        json={"mode": "freeze", "reason": "suspicious vendor activity"},
    )
    assert freeze.status_code == 200
    assert freeze.json()["mode"] == "freeze"

    blocked = call(
        api,
        "backend",
        "POST",
        "/runs",
        tokens["clerk"],
        files={
            "file": ("inv.txt", b"Vendor: Contoso Cloud Services\nTotal: 10.00\n", "text/plain")
        },
    )
    assert blocked.status_code == 423

    pending = store.db.one("SELECT id FROM runs WHERE status = 'proposed' LIMIT 1")
    if pending is not None:
        approve = call(api, "backend", "POST", f"/runs/{pending['id']}/approve", tokens["approver"])
        assert approve.status_code == 423

    unfreeze = call(
        api,
        "control",
        "POST",
        "/state",
        tokens["admin"],
        json={"mode": "normal", "reason": "cleared"},
    )
    assert unfreeze.status_code == 200
    assert unfreeze.json()["mode"] == "normal"


def test_control_plane_is_admin_only(api, tokens):
    response = call(
        api,
        "control",
        "POST",
        "/state",
        tokens["approver"],
        json={"mode": "freeze", "reason": "nope"},
    )
    assert response.status_code == 403


def test_unauthenticated_requests_are_rejected(api):
    assert api["backend"].get("/runs").status_code == 401
    assert (
        api["backend"].post("/runs", files={"file": ("inv.txt", b"x", "text/plain")}).status_code
        == 401
    )


def test_upload_validation(api, tokens):
    bad_type = call(
        api,
        "backend",
        "POST",
        "/runs",
        tokens["clerk"],
        files={"file": ("payload.exe", b"MZ", "application/octet-stream")},
    )
    assert bad_type.status_code == 422

    too_big = call(
        api,
        "backend",
        "POST",
        "/runs",
        tokens["clerk"],
        files={"file": ("big.txt", b"a" * (2 * 1024 * 1024 + 1), "text/plain")},
    )
    assert too_big.status_code == 413


def test_sandbox_limits(api, tokens):
    ok = call(
        api,
        "sandbox",
        "POST",
        "/run",
        tokens["agent"],
        json={"kind": "scrub_control_chars", "payload": "a\x00b"},
    )
    assert ok.status_code == 200
    assert ok.json()["limits"]["network"] == "denied"

    bad_json = call(
        api, "sandbox", "POST", "/run", tokens["agent"], json={"kind": "parse_json", "payload": "{"}
    )
    assert bad_json.status_code == 422

    forbidden = call(
        api,
        "sandbox",
        "POST",
        "/run",
        tokens["clerk"],
        json={"kind": "extract_text", "payload": "hi"},
    )
    assert forbidden.status_code == 403


def test_data_loader_end_to_end(api, tokens):
    from services.data_loader import loader

    report = loader.validate(SAMPLES.parent / "vendors.csv")
    assert report.ok
    created = loader.load([dict(row) for row in report.rows])
    assert len(created) == 3
    vendors = call(api, "backend", "GET", "/vendors", tokens["clerk"]).json()
    assert {"Northwind Traders", "Contoso Cloud Services", "Fabrikam Consulting"} <= {
        vendor["name"] for vendor in vendors
    }
