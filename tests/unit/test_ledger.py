from __future__ import annotations

import sqlite3

import pytest
from fastapi.testclient import TestClient

from argos_core.auth import issue_token
from argos_core.db import Database
from services.ledger import main as ledger


@pytest.fixture()
def stack(monkeypatch):
    database = Database(":memory:")
    monkeypatch.setattr(ledger, "db", database)
    ledger.init_db(database)
    return TestClient(ledger.app), database


def auth(role: str = "approver") -> dict[str, str]:
    return {"Authorization": f"Bearer {issue_token('tester', role)}"}


def balanced_payload(key: str = "k1", amount: int = 1000):
    return {
        "idempotency_key": key,
        "description": "Test invoice",
        "lines": [
            {"account": "6100", "debit_cents": amount, "credit_cents": 0},
            {"account": "2000", "debit_cents": 0, "credit_cents": amount},
        ],
    }


def test_post_balanced_transaction(stack):
    client, _ = stack
    response = client.post("/txns", json=balanced_payload(), headers=auth())
    assert response.status_code == 201
    body = response.json()
    assert len(body["postings"]) == 2
    assert body["created_by"] == "tester"


def test_unbalanced_transaction_is_rejected(stack):
    client, _ = stack
    payload = balanced_payload("k2")
    payload["lines"][1]["credit_cents"] = 999
    response = client.post("/txns", json=payload, headers=auth())
    assert response.status_code == 422
    assert "does not balance" in response.json()["detail"]


def test_unknown_account_is_rejected(stack):
    client, _ = stack
    payload = balanced_payload("k3")
    payload["lines"][0]["account"] = "9999"
    response = client.post("/txns", json=payload, headers=auth())
    assert response.status_code == 422
    assert "unknown accounts" in response.json()["detail"]


def test_idempotency_key_returns_original_transaction(stack):
    client, _ = stack
    first = client.post("/txns", json=balanced_payload("same-key"), headers=auth())
    second = client.post("/txns", json=balanced_payload("same-key"), headers=auth())
    assert first.status_code == 201
    assert second.status_code == 201
    assert first.json()["id"] == second.json()["id"]


def test_agent_cannot_post(stack):
    client, _ = stack
    response = client.post("/txns", json=balanced_payload("agent"), headers=auth("agent"))
    assert response.status_code == 403


def test_unauthenticated_request_is_rejected(stack):
    client, _ = stack
    response = client.post("/txns", json=balanced_payload("anon"))
    assert response.status_code == 401


def test_ledger_is_append_only(stack):
    client, database = stack
    txn = client.post("/txns", json=balanced_payload("append"), headers=auth()).json()
    with pytest.raises(sqlite3.IntegrityError):
        database.execute("UPDATE postings SET debit_cents = 1 WHERE txn_id = ?", (txn["id"],))
    with pytest.raises(sqlite3.IntegrityError):
        database.execute("DELETE FROM txns WHERE id = ?", (txn["id"],))


def test_trial_balance_stays_balanced(stack):
    client, _ = stack
    client.post("/txns", json=balanced_payload("tb"), headers=auth())
    response = client.get("/trial-balance", headers=auth("auditor"))
    assert response.status_code == 200
    assert response.json()["balanced"] is True
