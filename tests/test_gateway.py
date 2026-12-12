"""Tests for the governance gateway: the read/write/record integration."""

from __future__ import annotations

import pytest

from gateway.core import GatewayError, GovernanceGateway
from tests.conftest import config, deploy

# --- reads ----------------------------------------------------------------

def test_list_services_returns_seed(gateway: GovernanceGateway) -> None:
    services = gateway.list_services()
    ids = {s["service_id"] for s in services}
    assert "payments-api" in ids
    assert "fraud-scorer" in ids


def test_get_unknown_service_raises(gateway: GovernanceGateway) -> None:
    with pytest.raises(GatewayError):
        gateway.get_service("does-not-exist")


def test_evaluate_action_does_not_record(gateway: GovernanceGateway) -> None:
    gateway.evaluate_action(deploy("payments-api", version="5.0.0"))
    assert gateway.list_decision_records() == []


def test_evaluate_unknown_service_raises(gateway: GovernanceGateway) -> None:
    with pytest.raises(GatewayError):
        gateway.evaluate_action(deploy("nope"))


# --- blocked actions change nothing --------------------------------------

def test_blocked_action_makes_no_change(gateway: GovernanceGateway) -> None:
    # fraud-scorer has an open incident -> GOV004 blocks everything
    before = gateway.get_service("fraud-scorer")["current_version"]
    result = gateway.request_action(deploy("fraud-scorer", version="9.9.9"))
    after = gateway.get_service("fraud-scorer")["current_version"]
    assert result["decision"] == "blocked"
    assert before == after


def test_blocked_action_still_recorded(gateway: GovernanceGateway) -> None:
    result = gateway.request_action(deploy("fraud-scorer", version="9.9.9"))
    record = gateway.get_decision_record(result["decision_record_id"])
    assert record is not None
    assert record["decision"] == "blocked"


def test_blocked_action_names_the_rule(gateway: GovernanceGateway) -> None:
    result = gateway.request_action(deploy("fraud-scorer", version="9.9.9"))
    rule_ids = {r["rule_id"] for r in result["blocking_rules"]}
    assert "GOV004" in rule_ids


# --- allowed actions execute ---------------------------------------------

def test_allowed_deployment_executes(gateway: GovernanceGateway) -> None:
    # notification-worker: production, supporting, no incident, but no change
    # record -> a deploy is blocked by GOV001. Use a config change instead,
    # which GOV001 does not govern.
    result = gateway.request_action(config("notification-worker", key="batch_size", value="250"))
    assert result["decision"] == "allowed"
    svc = gateway.get_service("notification-worker")
    assert svc["config"]["batch_size"] == "250"


def test_allowed_deployment_updates_version(gateway: GovernanceGateway) -> None:
    # payments-api has a passing change record -> production deploy allowed
    result = gateway.request_action(deploy("payments-api", version="5.0.0"))
    assert result["decision"] == "allowed"
    svc = gateway.get_service("payments-api")
    assert svc["current_version"] == "5.0.0"
    assert svc["previous_version"] == "4.2.1"


def test_allowed_config_change_executes(gateway: GovernanceGateway) -> None:
    result = gateway.request_action(
        config("payments-api", key="timeout_ms", value="5000", change_window_open=True)
    )
    assert result["decision"] == "allowed"
    assert gateway.get_service("payments-api")["config"]["timeout_ms"] == "5000"


def test_consequential_config_blocked_without_window(gateway: GovernanceGateway) -> None:
    result = gateway.request_action(config("payments-api", key="timeout_ms", value="5000"))
    assert result["decision"] == "blocked"
    # unchanged
    assert gateway.get_service("payments-api")["config"]["timeout_ms"] == "3000"


# --- decision records -----------------------------------------------------

def test_every_action_produces_a_record(gateway: GovernanceGateway) -> None:
    gateway.request_action(deploy("payments-api", version="5.0.0"))
    gateway.request_action(deploy("fraud-scorer", version="9.9.9"))
    assert len(gateway.list_decision_records()) == 2


def test_record_captures_input_state(gateway: GovernanceGateway) -> None:
    result = gateway.request_action(deploy("payments-api", version="5.0.0"))
    record = gateway.get_decision_record(result["decision_record_id"])
    # input_state reflects the world BEFORE the change
    assert record["input_state"]["current_version"] == "4.2.1"


def test_record_captures_all_rule_results(gateway: GovernanceGateway) -> None:
    result = gateway.request_action(deploy("payments-api", version="5.0.0"))
    record = gateway.get_decision_record(result["decision_record_id"])
    assert len(record["rule_results"]) == 7


def test_record_ids_are_sequential(gateway: GovernanceGateway) -> None:
    r1 = gateway.request_action(deploy("payments-api", version="5.0.0"))
    r2 = gateway.request_action(config("notification-worker", value="x"))
    assert r1["decision_record_id"] == "DR-000001"
    assert r2["decision_record_id"] == "DR-000002"


# --- integrity ------------------------------------------------------------

def test_records_verify_by_default(gateway: GovernanceGateway) -> None:
    gateway.request_action(deploy("payments-api", version="5.0.0"))
    result = gateway.verify_log()
    assert result["verified"] == 1
    assert result["tampered"] == []


def test_tampering_is_detected(gateway: GovernanceGateway) -> None:
    gateway.request_action(deploy("payments-api", version="5.0.0"))
    # mutate a stored record in place
    gateway.log.all()[0].outcome = "tampered outcome"
    result = gateway.verify_log()
    assert result["tampered"] == ["DR-000001"]


def test_record_dict_flags_integrity(gateway: GovernanceGateway) -> None:
    result = gateway.request_action(deploy("payments-api", version="5.0.0"))
    record = gateway.get_decision_record(result["decision_record_id"])
    assert record["integrity_verified"] is True


# --- policy exposure ------------------------------------------------------

def test_get_policy_lists_rules(gateway: GovernanceGateway) -> None:
    policy = gateway.get_policy()
    assert len(policy) == 7
    assert all("rule_id" in r and "description" in r for r in policy)