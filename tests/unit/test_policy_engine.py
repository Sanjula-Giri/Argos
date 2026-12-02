from __future__ import annotations

import pytest

from services.policy.engine import PolicySyntaxError, decide, parse_policy

POLICY_SOURCE = """
permit "agent-proposes" when action == "ledger:propose" and principal.role == "agent";
forbid "agent-never-posts" when action == "ledger:post" and principal.role == "agent";
permit "approver-posts-under-threshold"
  when action == "ledger:post" and principal.role == "approver" and resource.amount_cents <= 500000;
forbid "large-payments-need-two-approvers"
  when action == "ledger:post" and resource.amount_cents > 500000 and context.approver_count < 2;
permit "two-approvers-post-large-payments"
  when action == "ledger:post" and principal.role == "approver" and resource.amount_cents > 500000 and context.approver_count >= 2;
permit "watch-mode-needs-permit"
  when action == "sandbox:run" and (context.mode == "normal" or context.mode == "watch") and not context.blocked;
"""


@pytest.fixture()
def policies():
    return parse_policy(POLICY_SOURCE)


def request(role: str, action: str, **kwargs):
    return {
        "principal": {"id": "u1", "role": role},
        "action": action,
        "resource": kwargs.get("resource", {}),
        "context": kwargs.get("context", {}),
    }


def test_agent_may_propose(policies):
    outcome = decide(policies, request("agent", "ledger:propose"))
    assert outcome.decision == "allow"
    assert outcome.matched == ["agent-proposes"]


def test_agent_may_never_post(policies):
    outcome = decide(policies, request("agent", "ledger:post", resource={"amount_cents": 100}))
    assert outcome.decision == "deny"
    assert "agent-never-posts" in outcome.matched


def test_unmatched_action_is_denied_by_default(policies):
    outcome = decide(policies, request("approver", "ledger:delete"))
    assert outcome.decision == "deny"
    assert outcome.reasons == ["no permit matched: default deny"]


def test_approver_posts_small_amount(policies):
    outcome = decide(
        policies, request("approver", "ledger:post", resource={"amount_cents": 250000})
    )
    assert outcome.decision == "allow"


def test_large_payment_needs_two_approvers(policies):
    single = decide(
        policies,
        request(
            "approver",
            "ledger:post",
            resource={"amount_cents": 900000},
            context={"approver_count": 1},
        ),
    )
    double = decide(
        policies,
        request(
            "approver",
            "ledger:post",
            resource={"amount_cents": 900000},
            context={"approver_count": 2},
        ),
    )
    assert single.decision == "deny"
    assert "large-payments-need-two-approvers" in single.matched
    assert double.decision == "allow"


def test_boolean_expression_precedence(policies):
    assert (
        decide(policies, request("agent", "sandbox:run", context={"mode": "normal"})).decision
        == "allow"
    )
    assert (
        decide(policies, request("agent", "sandbox:run", context={"mode": "freeze"})).decision
        == "deny"
    )
    assert (
        decide(
            policies, request("agent", "sandbox:run", context={"mode": "normal", "blocked": True})
        ).decision
        == "deny"
    )


def test_missing_fields_do_not_match(policies):
    outcome = decide(policies, request("approver", "ledger:post"))
    assert outcome.decision == "deny"


def test_malformed_policy_is_rejected():
    with pytest.raises(PolicySyntaxError):
        parse_policy('allow "oops" when action == "x";')


def test_repository_policy_set_loads():
    from pathlib import Path

    from services.policy.engine import load_policies

    policies = load_policies(
        Path(__file__).resolve().parents[2] / "services" / "policy" / "policies"
    )
    assert len(policies) >= 8
    assert (
        decide(
            policies,
            request(
                "approver",
                "ledger:post",
                resource={"amount_cents": 1000},
                context={"approver_count": 1},
            ),
        ).decision
        == "allow"
    )
