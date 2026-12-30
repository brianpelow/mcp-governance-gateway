"""The policy engine.

Every rule is a named, deterministic predicate. An action is allowed only if
every applicable rule passes. No language model participates in the decision;
given the same request and the same service state, the outcome is always
identical.

The engine blocks rather than warns. A rule that fails stops the action. This
follows the deliberate design choice in the image-governance-pipeline control plane: a
control that only warns is a control that is routinely ignored.
"""

from __future__ import annotations

from collections.abc import Callable

from gateway.models import (
    ActionRequest,
    ActionType,
    Criticality,
    Decision,
    Environment,
    PolicyResult,
    RuleResult,
    Service,
)

# A rule is a function of (request, service) -> RuleResult. Rules are pure.
Rule = Callable[[ActionRequest, Service], RuleResult]


def _applies(request: ActionRequest, *types: ActionType) -> bool:
    return request.action_type in types


def rule_production_requires_change_record(req: ActionRequest, svc: Service) -> RuleResult:
    """No deployment to production without a passing change record."""
    rule_id = "GOV001"
    desc = "Production deployment requires a passing change record"
    if not _applies(req, ActionType.DEPLOYMENT):
        return RuleResult(rule_id, desc, True, "Not a deployment; rule does not apply.")
    if svc.environment is not Environment.PRODUCTION:
        return RuleResult(rule_id, desc, True, "Target is not production.")
    if svc.has_passing_change_record:
        return RuleResult(rule_id, desc, True, "Change record present.")
    return RuleResult(
        rule_id, desc, False,
        "Deployment to production blocked: no passing change record on the service.",
    )


def rule_consequential_config_needs_window(req: ActionRequest, svc: Service) -> RuleResult:
    """Config changes to a consequential service require an open change window."""
    rule_id = "GOV002"
    desc = "Consequential-service config change requires an open change window"
    if not _applies(req, ActionType.CONFIG_CHANGE):
        return RuleResult(rule_id, desc, True, "Not a config change; rule does not apply.")
    if svc.criticality is not Criticality.CONSEQUENTIAL:
        return RuleResult(rule_id, desc, True, "Service is not consequential.")
    if req.change_window_open:
        return RuleResult(rule_id, desc, True, "Change window is open.")
    return RuleResult(
        rule_id, desc, False,
        "Config change to a consequential service blocked: no open change window.",
    )


def rule_rollback_no_schema_cross(req: ActionRequest, svc: Service) -> RuleResult:
    """A rollback must not cross a schema-version boundary."""
    rule_id = "GOV003"
    desc = "Rollback must not cross a schema-version boundary"
    if not _applies(req, ActionType.ROLLBACK):
        return RuleResult(rule_id, desc, True, "Not a rollback; rule does not apply.")
    if req.target_schema_version == 0 or req.target_schema_version == svc.schema_version:
        return RuleResult(rule_id, desc, True, "No schema-version change.")
    return RuleResult(
        rule_id, desc, False,
        f"Rollback blocked: target schema v{req.target_schema_version} differs from "
        f"current v{svc.schema_version}. A schema-crossing rollback needs manual review.",
    )


def rule_no_action_during_incident(req: ActionRequest, svc: Service) -> RuleResult:
    """No write action on a service with an open incident."""
    rule_id = "GOV004"
    desc = "No write action while the service has an open incident"
    if not svc.has_open_incident:
        return RuleResult(rule_id, desc, True, "No open incident.")
    return RuleResult(
        rule_id, desc, False,
        "Action blocked: the service has an open incident. Stabilize before changing.",
    )


def rule_deployment_names_a_version(req: ActionRequest, svc: Service) -> RuleResult:
    """A deployment must name a target version."""
    rule_id = "GOV005"
    desc = "Deployment must specify a target version"
    if not _applies(req, ActionType.DEPLOYMENT):
        return RuleResult(rule_id, desc, True, "Not a deployment; rule does not apply.")
    if req.target_version.strip():
        return RuleResult(rule_id, desc, True, "Target version specified.")
    return RuleResult(rule_id, desc, False, "Deployment blocked: no target version given.")


def rule_rollback_has_prior_version(req: ActionRequest, svc: Service) -> RuleResult:
    """A rollback requires a known previous version to return to."""
    rule_id = "GOV006"
    desc = "Rollback requires a known previous version"
    if not _applies(req, ActionType.ROLLBACK):
        return RuleResult(rule_id, desc, True, "Not a rollback; rule does not apply.")
    if svc.previous_version.strip():
        return RuleResult(rule_id, desc, True, "Previous version on record.")
    return RuleResult(
        rule_id, desc, False,
        "Rollback blocked: no previous version on record to return to.",
    )


def rule_action_requires_delegation(req: ActionRequest, svc: Service) -> RuleResult:
    """Every write runs under a live grant from a named human, issued to this actor."""
    rule_id = "GOV007"
    desc = "Write action requires a live delegation from a named human to this actor"
    if not req.grant_id.strip():
        return RuleResult(rule_id, desc, False, "Action blocked: no delegation named.")
    grant = next((d for d in svc.delegations if d.grant_id == req.grant_id), None)
    if grant is None:
        return RuleResult(
            rule_id, desc, False,
            f"Action blocked: grant {req.grant_id} is not on record for this service.",
        )
    if grant.actor != req.actor:
        return RuleResult(
            rule_id, desc, False,
            f"Action blocked: grant {grant.grant_id} was issued to {grant.actor}, "
            f"not {req.actor}. Another actor's grant is not authority.",
        )
    if not grant.delegator.strip():
        return RuleResult(
            rule_id, desc, False,
            f"Action blocked: grant {grant.grant_id} names no human delegator.",
        )
    if req.action_type not in grant.actions:
        return RuleResult(
            rule_id, desc, False,
            f"Action blocked: grant {grant.grant_id} does not cover {req.action_type.value}.",
        )
    if grant.expired:
        return RuleResult(
            rule_id, desc, False,
            f"Action blocked: grant {grant.grant_id} has expired. Renewal is a human decision.",
        )
    return RuleResult(
        rule_id, desc, True,
        f"Acting under grant {grant.grant_id}, delegated by {grant.delegator}.",
    )


# Evaluation order is stable so decision records are reproducible.
DEFAULT_RULES: tuple[Rule, ...] = (
    rule_action_requires_delegation,
    rule_no_action_during_incident,
    rule_production_requires_change_record,
    rule_consequential_config_needs_window,
    rule_rollback_no_schema_cross,
    rule_deployment_names_a_version,
    rule_rollback_has_prior_version,
)


class PolicyEngine:
    """Evaluates an action request against a fixed, ordered set of rules."""

    def __init__(self, rules: tuple[Rule, ...] = DEFAULT_RULES) -> None:
        self._rules = rules

    def evaluate(self, request: ActionRequest, service: Service) -> PolicyResult:
        results = [rule(request, service) for rule in self._rules]
        decision = Decision.ALLOWED if all(r.passed for r in results) else Decision.BLOCKED
        return PolicyResult(decision=decision, rule_results=results)

    def describe_rules(self) -> list[dict[str, str]]:
        """Human-readable list of the active policy, for the get_policy tool."""
        described = []
        for rule in self._rules:
            # Evaluate against a permissive dummy to extract id and description.
            from gateway.models import ActionRequest as AR
            from gateway.models import Service as S

            dummy_req = AR(action_type=ActionType.DEPLOYMENT, service_id="_", actor="_")
            dummy_svc = S(
                service_id="_",
                name="_",
                criticality=Criticality.ADVISORY,
                environment=Environment.DEVELOPMENT,
                current_version="_",
            )
            r = rule(dummy_req, dummy_svc)
            described.append({"rule_id": r.rule_id, "description": r.description})
        return described