"""The simulated target environment.

A system-of-record the server fully owns. Write actions mutate this in-memory
model, never real infrastructure. The seed data is a generic set of services
typical of a regulated institution, constructed to exercise every policy rule.
"""

from __future__ import annotations

from gateway.models import ActionType, Criticality, Delegation, Environment, Service

ALL_ACTIONS = (ActionType.DEPLOYMENT, ActionType.CONFIG_CHANGE, ActionType.ROLLBACK)


def _grant(service_id: str, delegator: str, expired: bool = False) -> tuple[Delegation, ...]:
    return (
        Delegation(
            grant_id=f"DG-{service_id}",
            actor="agent",
            delegator=delegator,
            actions=ALL_ACTIONS,
            expired=expired,
        ),
    )


def seed_services() -> dict[str, Service]:
    """A deterministic starting environment."""
    services = [
        Service(
            service_id="payments-api",
            name="Payments API",
            criticality=Criticality.CONSEQUENTIAL,
            environment=Environment.PRODUCTION,
            current_version="4.2.1",
            previous_version="4.2.0",
            schema_version=3,
            config={"timeout_ms": "3000", "max_retries": "2"},
            has_open_incident=False,
            has_passing_change_record=True,
            owner="payments-platform",
            delegations=_grant("payments-api", "payments-platform-lead"),
        ),
        Service(
            service_id="fraud-scorer",
            name="Fraud Scoring Service",
            criticality=Criticality.CONSEQUENTIAL,
            environment=Environment.PRODUCTION,
            current_version="2.8.0",
            previous_version="2.7.4",
            schema_version=2,
            config={"threshold": "0.85", "model_id": "fraud-v12"},
            has_open_incident=True,
            has_passing_change_record=True,
            owner="risk-platform",
            delegations=_grant("fraud-scorer", "risk-platform-lead"),
        ),
        Service(
            service_id="notification-worker",
            name="Notification Worker",
            criticality=Criticality.SUPPORTING,
            environment=Environment.PRODUCTION,
            current_version="1.5.2",
            previous_version="1.5.1",
            schema_version=1,
            config={"batch_size": "100"},
            has_open_incident=False,
            has_passing_change_record=False,
            owner="messaging-platform",
            delegations=_grant("notification-worker", "messaging-platform-lead"),
        ),
        Service(
            service_id="reporting-dashboard",
            name="Reporting Dashboard",
            criticality=Criticality.ADVISORY,
            environment=Environment.STAGING,
            current_version="0.9.0",
            previous_version="",
            schema_version=1,
            config={"refresh_seconds": "60"},
            has_open_incident=False,
            has_passing_change_record=False,
            owner="analytics",
            delegations=_grant("reporting-dashboard", "analytics-lead"),
        ),
    ]
    return {s.service_id: s for s in services}


class SimulatedEnvironment:
    """Holds service state and applies successful actions to it."""

    def __init__(self) -> None:
        self._services = seed_services()

    def list_services(self) -> list[Service]:
        return [self._services[k] for k in sorted(self._services)]

    def get(self, service_id: str) -> Service | None:
        return self._services.get(service_id)

    def apply_deployment(self, service_id: str, version: str) -> str:
        svc = self._services[service_id]
        svc.previous_version = svc.current_version
        svc.current_version = version
        return f"Deployed {version} to {service_id}. Previous version {svc.previous_version} retained."

    def apply_config_change(self, service_id: str, key: str, value: str) -> str:
        svc = self._services[service_id]
        old = svc.config.get(key, "(unset)")
        svc.config[key] = value
        return f"Config on {service_id}: {key} changed from {old} to {value}."

    def apply_rollback(self, service_id: str, version: str) -> str:
        svc = self._services[service_id]
        current = svc.current_version
        svc.current_version = version
        svc.previous_version = current
        return f"Rolled back {service_id} from {current} to {version}."