"""Tests for the deterministic policy engine.

Each rule gets a block case and an allow case. A rule that only ever passes,
or only ever blocks, is not enforcing anything.
"""

from __future__ import annotations

from gateway.models import (
    ActionRequest,
    ActionType,
    Criticality,
    Decision,
    Environment,
    Service,
)
from gateway.policy import PolicyEngine
from tests.conftest import config, deploy, grant, rollback


def svc(**kw) -> Service:
    base = dict(
        service_id="svc",
        name="Service",
        criticality=Criticality.SUPPORTING,
        environment=Environment.PRODUCTION,
        current_version="1.0.0",
        previous_version="0.9.0",
        schema_version=2,
        has_passing_change_record=True,
        has_open_incident=False,
        delegations=(grant("svc"),),
    )
    base.update(kw)
    return Service(**base)


def blocked_rules(result) -> set[str]:
    return {r.rule_id for r in result.blocking_rules}


ENGINE = PolicyEngine()


# GOV001 - production requires change record
def test_prod_deploy_without_change_record_blocked() -> None:
    result = ENGINE.evaluate(deploy("svc"), svc(has_passing_change_record=False))
    assert result.decision is Decision.BLOCKED
    assert "GOV001" in blocked_rules(result)


def test_prod_deploy_with_change_record_allowed() -> None:
    result = ENGINE.evaluate(deploy("svc"), svc(has_passing_change_record=True))
    assert "GOV001" not in blocked_rules(result)


def test_nonprod_deploy_skips_change_record_rule() -> None:
    result = ENGINE.evaluate(
        deploy("svc"), svc(environment=Environment.STAGING, has_passing_change_record=False)
    )
    assert "GOV001" not in blocked_rules(result)


# GOV002 - consequential config needs window
def test_consequential_config_without_window_blocked() -> None:
    result = ENGINE.evaluate(
        config("svc"), svc(criticality=Criticality.CONSEQUENTIAL)
    )
    assert "GOV002" in blocked_rules(result)


def test_consequential_config_with_window_allowed() -> None:
    result = ENGINE.evaluate(
        config("svc", change_window_open=True), svc(criticality=Criticality.CONSEQUENTIAL)
    )
    assert "GOV002" not in blocked_rules(result)


def test_supporting_config_skips_window_rule() -> None:
    result = ENGINE.evaluate(config("svc"), svc(criticality=Criticality.SUPPORTING))
    assert "GOV002" not in blocked_rules(result)


# GOV003 - rollback must not cross schema boundary
def test_rollback_crossing_schema_blocked() -> None:
    result = ENGINE.evaluate(
        rollback("svc", target_schema_version=1), svc(schema_version=2)
    )
    assert "GOV003" in blocked_rules(result)


def test_rollback_same_schema_allowed() -> None:
    result = ENGINE.evaluate(
        rollback("svc", target_schema_version=2), svc(schema_version=2)
    )
    assert "GOV003" not in blocked_rules(result)


def test_rollback_unspecified_schema_allowed() -> None:
    result = ENGINE.evaluate(rollback("svc", target_schema_version=0), svc(schema_version=2))
    assert "GOV003" not in blocked_rules(result)


# GOV004 - no action during incident
def test_action_during_incident_blocked() -> None:
    result = ENGINE.evaluate(deploy("svc"), svc(has_open_incident=True))
    assert "GOV004" in blocked_rules(result)


def test_action_without_incident_allowed() -> None:
    result = ENGINE.evaluate(deploy("svc"), svc(has_open_incident=False))
    assert "GOV004" not in blocked_rules(result)


def test_incident_blocks_every_action_type() -> None:
    s = svc(has_open_incident=True, criticality=Criticality.SUPPORTING)
    for req in (deploy("svc"), config("svc"), rollback("svc", target_schema_version=0)):
        assert "GOV004" in blocked_rules(ENGINE.evaluate(req, s))


# GOV005 - deployment names a version
def test_deploy_without_version_blocked() -> None:
    req = ActionRequest(action_type=ActionType.DEPLOYMENT, service_id="svc", actor="a", target_version="")
    assert "GOV005" in blocked_rules(ENGINE.evaluate(req, svc()))


# GOV006 - rollback needs prior version
def test_rollback_without_prior_version_blocked() -> None:
    result = ENGINE.evaluate(
        rollback("svc", target_schema_version=0), svc(previous_version="")
    )
    assert "GOV006" in blocked_rules(result)


# GOV007 - write action requires a live delegation
def test_action_without_grant_blocked() -> None:
    result = ENGINE.evaluate(deploy("svc", grant_id=""), svc())
    assert result.decision is Decision.BLOCKED
    assert "GOV007" in blocked_rules(result)


def test_action_under_live_grant_allowed() -> None:
    result = ENGINE.evaluate(deploy("svc"), svc())
    assert "GOV007" not in blocked_rules(result)


def test_unknown_grant_blocked() -> None:
    result = ENGINE.evaluate(deploy("svc", grant_id="DG-elsewhere"), svc())
    assert "GOV007" in blocked_rules(result)


def test_another_actors_grant_blocked() -> None:
    result = ENGINE.evaluate(deploy("svc", actor="peer-agent"), svc())
    assert "GOV007" in blocked_rules(result)


def test_grant_without_named_delegator_blocked() -> None:
    result = ENGINE.evaluate(deploy("svc"), svc(delegations=(grant("svc", delegator=""),)))
    assert "GOV007" in blocked_rules(result)


def test_action_outside_grant_scope_blocked() -> None:
    narrow = grant("svc", actions=(ActionType.CONFIG_CHANGE,))
    result = ENGINE.evaluate(deploy("svc"), svc(delegations=(narrow,)))
    assert "GOV007" in blocked_rules(result)


def test_expired_grant_blocked() -> None:
    result = ENGINE.evaluate(deploy("svc"), svc(delegations=(grant("svc", expired=True),)))
    assert "GOV007" in blocked_rules(result)


def test_missing_grant_blocks_every_action_type() -> None:
    for req in (
        deploy("svc", grant_id=""),
        config("svc", grant_id=""),
        rollback("svc", target_schema_version=0, grant_id=""),
    ):
        assert "GOV007" in blocked_rules(ENGINE.evaluate(req, svc()))


# aggregate behavior
def test_clean_action_allowed() -> None:
    result = ENGINE.evaluate(deploy("svc"), svc())
    assert result.decision is Decision.ALLOWED
    assert result.blocking_rules == []


def test_multiple_violations_all_reported() -> None:
    # production, no change record, AND open incident
    result = ENGINE.evaluate(
        deploy("svc"), svc(has_passing_change_record=False, has_open_incident=True)
    )
    assert {"GOV001", "GOV004"}.issubset(blocked_rules(result))


def test_evaluation_is_deterministic() -> None:
    s = svc(has_open_incident=True)
    first = ENGINE.evaluate(deploy("svc"), s)
    second = ENGINE.evaluate(deploy("svc"), s)
    assert blocked_rules(first) == blocked_rules(second)
    assert first.decision == second.decision


def test_every_rule_reports_a_result() -> None:
    """All rules run on every request, even ones that do not apply."""
    result = ENGINE.evaluate(deploy("svc"), svc())
    assert len(result.rule_results) == 7


def test_describe_rules_lists_all() -> None:
    described = ENGINE.describe_rules()
    ids = {r["rule_id"] for r in described}
    assert ids == {"GOV001", "GOV002", "GOV003", "GOV004", "GOV005", "GOV006", "GOV007"}