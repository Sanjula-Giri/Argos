from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from argos_core.auth import issue_token
from argos_core.db import Database
from services.audit_log import main as audit


def auth(role: str = "service") -> dict[str, str]:
    return {"Authorization": f"Bearer {issue_token('tester', role)}"}


@pytest.fixture()
def stack(monkeypatch, tmp_path):
    database = Database(":memory:")
    monkeypatch.setattr(audit, "db", database)
    monkeypatch.setattr(audit, "WORM_DIR", tmp_path / "worm")
    audit.init_db(database)
    return TestClient(audit.app), database, tmp_path


def test_writes_are_hash_chained(stack):
    client, _, _ = stack
    first = client.post(
        "/records", json={"action": "agent.propose", "decision": "allowed"}, headers=auth()
    )
    second = client.post(
        "/records", json={"action": "ledger.post", "decision": "allowed"}, headers=auth()
    )
    assert first.status_code == 201
    assert second.status_code == 201
    assert first.json()["prev_hash"] == "0" * 64
    assert second.json()["prev_hash"] == first.json()["hash"]
    assert client.get("/verify", headers=auth("auditor")).json()["ok"] is True


def test_tampering_is_detected(stack):
    client, database, _ = stack
    client.post("/records", json={"action": "agent.propose"}, headers=auth())
    client.post("/records", json={"action": "ledger.post"}, headers=auth())

    # Simulate an attacker who can write to the database: drop the guard,
    # change a record, and confirm the chain no longer verifies.
    database.execute("DROP TRIGGER records_no_update")
    database.execute("UPDATE records SET decision = 'allowed' WHERE seq = 1")

    result = client.get("/verify", headers=auth("auditor")).json()
    assert result["ok"] is False
    assert result["first_bad_seq"] == 1


def test_mirror_is_append_only(stack):
    client, _, tmp_path = stack
    client.post("/records", json={"action": "agent.propose"}, headers=auth())
    client.post("/records", json={"action": "ledger.post"}, headers=auth())
    lines = (tmp_path / "worm" / "audit.ndjson").read_text(encoding="utf-8").strip().splitlines()
    assert len(lines) == 2


def test_writes_require_service_or_human_role(stack):
    client, _, _ = stack
    response = client.post("/records", json={"action": "agent.propose"}, headers=auth("agent"))
    assert response.status_code == 403


def test_reads_require_auditor_or_service(stack):
    client, _, _ = stack
    assert client.get("/records", headers=auth("clerk")).status_code == 403
    assert client.get("/records", headers=auth("auditor")).status_code == 200
