"""Core domain models.

The simulated environment is a system-of-record the server fully owns. Nothing
here reaches real infrastructure. That is deliberate: a demonstration of
governed action must be safe to run and deterministic to test, which a real
deployment target is not.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum


class Criticality(str, Enum):
    CONSEQUENTIAL = "consequential"
    SUPPORTING = "supporting"
    ADVISORY = "advisory"


class Environment(str, Enum):
    DEVELOPMENT = "development"
    STAGING = "staging"
    PRODUCTION = "production"


class ActionType(str, Enum):
    DEPLOYMENT = "deployment"
    CONFIG_CHANGE = "config_change"
    ROLLBACK = "rollback"


class Decision(str, Enum):
    ALLOWED = "allowed"
    BLOCKED = "blocked"


@dataclass(frozen=True)
class Delegation:
    """A grant of authority from a named human to an acting agent.

    The service-of-record holds the grant, not the caller. An agent names the
    grant it is acting under; it does not get to assert that the grant is valid.
    Expiry is recorded state here, the same way an open incident is, so policy
    evaluation stays free of wall-clock time.
    """

    grant_id: str
    actor: str
    delegator: str
    actions: tuple[ActionType, ...]
    expired: bool = False

    def snapshot(self) -> dict:
        return {
            "grant_id": self.grant_id,
            "actor": self.actor,
            "delegator": self.delegator,
            "actions": [a.value for a in self.actions],
            "expired": self.expired,
        }


@dataclass
class Service:
    """A service in the simulated system-of-record."""

    service_id: str
    name: str
    criticality: Criticality
    environment: Environment
    current_version: str
    previous_version: str = ""
    schema_version: int = 1
    config: dict[str, str] = field(default_factory=dict)
    has_open_incident: bool = False
    has_passing_change_record: bool = False
    owner: str = ""
    delegations: tuple[Delegation, ...] = ()

    def snapshot(self) -> dict:
        """A serializable copy for the decision record's input state."""
        return {
            "service_id": self.service_id,
            "name": self.name,
            "criticality": self.criticality.value,
            "environment": self.environment.value,
            "current_version": self.current_version,
            "previous_version": self.previous_version,
            "schema_version": self.schema_version,
            "config": dict(self.config),
            "has_open_incident": self.has_open_incident,
            "has_passing_change_record": self.has_passing_change_record,
            "owner": self.owner,
            "delegations": [d.snapshot() for d in self.delegations],
        }


@dataclass(frozen=True)
class ActionRequest:
    """A requested write action, before any policy evaluation."""

    action_type: ActionType
    service_id: str
    actor: str
    target_version: str = ""
    config_key: str = ""
    config_value: str = ""
    target_schema_version: int = 0
    change_window_open: bool = False
    grant_id: str = ""

    def describe(self) -> str:
        if self.action_type is ActionType.DEPLOYMENT:
            return f"deploy {self.target_version} to {self.service_id}"
        if self.action_type is ActionType.CONFIG_CHANGE:
            return f"set {self.config_key}={self.config_value} on {self.service_id}"
        if self.action_type is ActionType.ROLLBACK:
            return f"roll back {self.service_id} to {self.target_version}"
        return f"unknown action on {self.service_id}"

    def payload(self) -> dict:
        return {
            "action_type": self.action_type.value,
            "service_id": self.service_id,
            "actor": self.actor,
            "target_version": self.target_version,
            "config_key": self.config_key,
            "config_value": self.config_value,
            "target_schema_version": self.target_schema_version,
            "change_window_open": self.change_window_open,
            "grant_id": self.grant_id,
        }


@dataclass(frozen=True)
class RuleResult:
    """The outcome of evaluating one policy rule."""

    rule_id: str
    description: str
    passed: bool
    detail: str = ""


@dataclass
class PolicyResult:
    """The aggregate outcome of evaluating all rules against a request."""

    decision: Decision
    rule_results: list[RuleResult] = field(default_factory=list)

    @property
    def blocking_rules(self) -> list[RuleResult]:
        return [r for r in self.rule_results if not r.passed]

    def summary(self) -> str:
        if self.decision is Decision.ALLOWED:
            return f"Allowed. {len(self.rule_results)} rule(s) evaluated, all passed."
        blockers = self.blocking_rules
        names = ", ".join(r.rule_id for r in blockers)
        return f"Blocked by {len(blockers)} rule(s): {names}."