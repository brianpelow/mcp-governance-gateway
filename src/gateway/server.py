"""The MCP server layer.

Thin adapter over GovernanceGateway. Every tool maps to a gateway method,
converts arguments into typed requests, and returns text content. All
governance logic lives in the core; this file only translates.
"""

from __future__ import annotations

import json
import os
from pathlib import Path

from mcp.server import Server
from mcp.server.stdio import stdio_server
from mcp.types import TextContent, Tool

from gateway.core import GatewayError, GovernanceGateway
from gateway.models import ActionRequest, ActionType

# Persist the decision log next to the process unless told otherwise.
LOG_PATH = Path(os.environ.get("GATEWAY_LOG_PATH", "decision_log.jsonl"))

app: Server = Server("mcp-governance-gateway")
_gateway: GovernanceGateway | None = None


def gateway() -> GovernanceGateway:
    global _gateway
    if _gateway is None:
        _gateway = GovernanceGateway(log_path=LOG_PATH)
    return _gateway


def _text(payload: object) -> list[TextContent]:
    return [TextContent(type="text", text=json.dumps(payload, indent=2))]


@app.list_tools()
async def list_tools() -> list[Tool]:
    return [
        Tool(
            name="list_services",
            description="List every service in the simulated environment with its current state.",
            inputSchema={"type": "object", "properties": {}},
        ),
        Tool(
            name="get_service",
            description="Get the full current state of one service.",
            inputSchema={
                "type": "object",
                "properties": {"service_id": {"type": "string"}},
                "required": ["service_id"],
            },
        ),
        Tool(
            name="get_policy",
            description="List the active governance policy rules that every write action is evaluated against.",
            inputSchema={"type": "object", "properties": {}},
        ),
        Tool(
            name="evaluate_action",
            description=(
                "Dry run. Evaluate a proposed action against policy WITHOUT executing it "
                "or writing a decision record. Use this to check whether an action would be allowed."
            ),
            inputSchema=_action_schema(),
        ),
        Tool(
            name="request_deployment",
            description=(
                "Request a deployment of a version to a service. Routed through policy. "
                "Executes only if allowed. Always produces a decision record."
            ),
            inputSchema={
                "type": "object",
                "properties": {
                    "service_id": {"type": "string"},
                    "target_version": {"type": "string"},
                    "actor": {"type": "string", "description": "Who is requesting the action."},
                    "change_window_open": {"type": "boolean", "default": False},
                },
                "required": ["service_id", "target_version", "actor"],
            },
        ),
        Tool(
            name="request_config_change",
            description=(
                "Request a configuration change on a service. Routed through policy. "
                "Executes only if allowed. Always produces a decision record."
            ),
            inputSchema={
                "type": "object",
                "properties": {
                    "service_id": {"type": "string"},
                    "config_key": {"type": "string"},
                    "config_value": {"type": "string"},
                    "actor": {"type": "string"},
                    "change_window_open": {"type": "boolean", "default": False},
                },
                "required": ["service_id", "config_key", "config_value", "actor"],
            },
        ),
        Tool(
            name="request_rollback",
            description=(
                "Request a rollback of a service to a prior version. Routed through policy. "
                "Executes only if allowed. Always produces a decision record."
            ),
            inputSchema={
                "type": "object",
                "properties": {
                    "service_id": {"type": "string"},
                    "target_version": {"type": "string"},
                    "actor": {"type": "string"},
                    "target_schema_version": {
                        "type": "integer",
                        "default": 0,
                        "description": "Schema version being rolled back to. 0 means no schema change.",
                    },
                },
                "required": ["service_id", "target_version", "actor"],
            },
        ),
        Tool(
            name="get_decision_record",
            description="Retrieve the full replay record for a past action by its record ID.",
            inputSchema={
                "type": "object",
                "properties": {"record_id": {"type": "string"}},
                "required": ["record_id"],
            },
        ),
        Tool(
            name="list_decision_records",
            description="List every decision record: the complete audit trail of actions attempted.",
            inputSchema={"type": "object", "properties": {}},
        ),
        Tool(
            name="verify_audit_trail",
            description=(
                "Verify the integrity of the decision log by recomputing each record's content hash. "
                "Reports how many records verify and any that have been tampered with."
            ),
            inputSchema={"type": "object", "properties": {}},
        ),
    ]


def _action_schema() -> dict:
    return {
        "type": "object",
        "properties": {
            "action_type": {
                "type": "string",
                "enum": ["deployment", "config_change", "rollback"],
            },
            "service_id": {"type": "string"},
            "actor": {"type": "string"},
            "target_version": {"type": "string", "default": ""},
            "config_key": {"type": "string", "default": ""},
            "config_value": {"type": "string", "default": ""},
            "target_schema_version": {"type": "integer", "default": 0},
            "change_window_open": {"type": "boolean", "default": False},
            "grant_id": {"type": "string", "default": ""},
        },
        "required": ["action_type", "service_id", "actor"],
    }


@app.call_tool()
async def call_tool(name: str, arguments: dict) -> list[TextContent]:
    g = gateway()
    try:
        if name == "list_services":
            return _text(g.list_services())

        if name == "get_service":
            return _text(g.get_service(arguments["service_id"]))

        if name == "get_policy":
            return _text(g.get_policy())

        if name == "evaluate_action":
            req = _build_request(arguments)
            result = g.evaluate_action(req)
            return _text(
                {
                    "decision": result.decision.value,
                    "summary": result.summary(),
                    "rules": [
                        {"rule_id": r.rule_id, "passed": r.passed, "detail": r.detail}
                        for r in result.rule_results
                    ],
                }
            )

        if name == "request_deployment":
            req = ActionRequest(
                action_type=ActionType.DEPLOYMENT,
                service_id=arguments["service_id"],
                actor=arguments["actor"],
                target_version=arguments["target_version"],
                change_window_open=arguments.get("change_window_open", False),
                grant_id=arguments.get("grant_id", ""),
            )
            return _text(g.request_action(req))

        if name == "request_config_change":
            req = ActionRequest(
                action_type=ActionType.CONFIG_CHANGE,
                service_id=arguments["service_id"],
                actor=arguments["actor"],
                config_key=arguments["config_key"],
                config_value=arguments["config_value"],
                change_window_open=arguments.get("change_window_open", False),
                grant_id=arguments.get("grant_id", ""),
            )
            return _text(g.request_action(req))

        if name == "request_rollback":
            req = ActionRequest(
                action_type=ActionType.ROLLBACK,
                service_id=arguments["service_id"],
                actor=arguments["actor"],
                target_version=arguments["target_version"],
                target_schema_version=arguments.get("target_schema_version", 0),
                grant_id=arguments.get("grant_id", ""),
            )
            return _text(g.request_action(req))

        if name == "get_decision_record":
            record = g.get_decision_record(arguments["record_id"])
            if record is None:
                return _text({"error": f"No record: {arguments['record_id']}"})
            return _text(record)

        if name == "list_decision_records":
            return _text(g.list_decision_records())

        if name == "verify_audit_trail":
            return _text(g.verify_log())

        return _text({"error": f"Unknown tool: {name}"})

    except GatewayError as exc:
        return _text({"error": str(exc)})
    except KeyError as exc:
        return _text({"error": f"Missing required argument: {exc}"})


def _build_request(arguments: dict) -> ActionRequest:
    return ActionRequest(
        action_type=ActionType(arguments["action_type"]),
        service_id=arguments["service_id"],
        actor=arguments["actor"],
        target_version=arguments.get("target_version", ""),
        config_key=arguments.get("config_key", ""),
        config_value=arguments.get("config_value", ""),
        target_schema_version=arguments.get("target_schema_version", 0),
        change_window_open=arguments.get("change_window_open", False),
        grant_id=arguments.get("grant_id", ""),
    )


async def _run() -> None:
    async with stdio_server() as (read_stream, write_stream):
        await app.run(read_stream, write_stream, app.create_initialization_options())


def main() -> None:
    import asyncio

    asyncio.run(_run())


if __name__ == "__main__":
    main()