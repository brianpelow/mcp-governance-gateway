"""Shared fixtures. All tests run in-memory; no network, no persisted log."""

from __future__ import annotations

import pytest

from gateway.core import GovernanceGateway
from gateway.models import (
    ActionRequest,
    ActionType,
    Criticality,
    Delegation,
    Environment,
    Service,
)

ALL_ACTIONS = (ActionType.DEPLOYMENT, ActionType.CONFIG_CHANGE, ActionType.ROLLBACK)


def grant(service_id: str = "svc", **kw) -> Delegation:
    """A live grant to the default test actor, overridable field by field."""
    base = dict(
        grant_id=f"DG-{service_id}",
        actor="agent",
        delegator="service-owner",
        actions=ALL_ACTIONS,
        expired=False,
    )
    base.update(kw)
    return Delegation(**base)


@pytest.fixture
def gateway() -> GovernanceGateway:
    """A gateway with an in-memory decision log (log_path=None)."""
    return GovernanceGateway(log_path=None)


@pytest.fixture
def clean_prod_service() -> Service:
    """A production service that satisfies every rule."""
    return Service(
        service_id="svc",
        name="Service",
        criticality=Criticality.SUPPORTING,
        environment=Environment.PRODUCTION,
        current_version="1.0.0",
        previous_version="0.9.0",
        schema_version=1,
        has_passing_change_record=True,
        delegations=(grant("svc"),),
    )


def deploy(service_id: str, version: str = "2.0.0", actor: str = "agent", **kw) -> ActionRequest:
    kw.setdefault("grant_id", f"DG-{service_id}")
    return ActionRequest(
        action_type=ActionType.DEPLOYMENT,
        service_id=service_id,
        actor=actor,
        target_version=version,
        **kw,
    )


def config(service_id: str, key: str = "k", value: str = "v", actor: str = "agent", **kw) -> ActionRequest:
    kw.setdefault("grant_id", f"DG-{service_id}")
    return ActionRequest(
        action_type=ActionType.CONFIG_CHANGE,
        service_id=service_id,
        actor=actor,
        config_key=key,
        config_value=value,
        **kw,
    )


def rollback(service_id: str, version: str = "1.0.0", actor: str = "agent", **kw) -> ActionRequest:
    kw.setdefault("grant_id", f"DG-{service_id}")
    return ActionRequest(
        action_type=ActionType.ROLLBACK,
        service_id=service_id,
        actor=actor,
        target_version=version,
        **kw,
    )