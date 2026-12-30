# mcp-governance-gateway

> An MCP server for governed agentic action. Every write routes through deterministic policy evaluation before it executes, and every action -- allowed or blocked -- produces an immutable, hash-sealed decision record.

![CI](https://github.com/brianpelow/mcp-governance-gateway/actions/workflows/ci.yml/badge.svg)
![License](https://img.shields.io/badge/license-Apache%202.0-blue.svg)
![Python](https://img.shields.io/badge/python-3.12+-green.svg)
![MCP](https://img.shields.io/badge/MCP-compatible-purple.svg)

## What this is

Most MCP servers let an agent read. This one lets an agent **act** -- deploy a version, change a config, roll back -- but no action executes until a deterministic policy engine clears it, and every attempt is written to an append-only audit trail with a content hash that makes tampering detectable.

It is the control-plane thesis from [image-governance-pipeline](https://github.com/brianpelow/image-governance-pipeline) and the replay imperative from [ai-governance-framework](https://github.com/brianpelow/ai-governance-framework), expressed as an MCP interface: **agentic action under governance.**

## What this is not

This is a demonstration server. It acts against a **simulated environment** it fully owns -- an in-memory system-of-record with a handful of services. **It does not touch real infrastructure.** That is deliberate: a demonstration of governed action has to be safe to run and deterministic to test, which a live deployment target is not. The governance flow it demonstrates is the real thing; the target it acts on is not.

## The flow

Every write action follows the same path:
The input state is captured **before** execution, so the record reflects the world the policy actually evaluated rather than the world after the action landed. A record that captured post-change state would be unreplayable.

## Tools

| Tool | Kind | Description |
|------|------|-------------|
| `list_services` | read | Every service in the simulated environment |
| `get_service` | read | Full current state of one service |
| `get_policy` | read | The active governance rules |
| `evaluate_action` | read | Dry run: what would policy decide? No execution, no record. |
| `request_deployment` | write | Deploy a version, policy-gated |
| `request_config_change` | write | Change a config value, policy-gated |
| `request_rollback` | write | Roll back to a prior version, policy-gated |
| `get_decision_record` | read | The full replay record for a past action |
| `list_decision_records` | read | The complete audit trail |
| `verify_audit_trail` | read | Recompute every record hash and report tampering |

## The policy

Every rule is a named, inspectable predicate. An action is allowed only if all applicable rules pass. No language model participates in the decision.

| Rule | Blocks |
|------|--------|
| GOV001 | Production deployment without a passing change record |
| GOV002 | Config change to a consequential service outside a change window |
| GOV003 | Rollback that crosses a schema-version boundary |
| GOV004 | Any action on a service with an open incident |
| GOV005 | Deployment with no target version |
| GOV006 | Rollback with no prior version on record |
| GOV007 | Any write without a live delegation from a named human, issued to the requesting actor and covering the action |

The engine blocks rather than warns. A control that only warns is a control that is routinely ignored -- the same design choice made in the image-governance-pipeline control plane.

## The decision record

Every action attempt produces a record containing the actor, the requested action, the complete input state at request time, every policy rule evaluated with its result, the final decision, and the outcome. A SHA-256 hash over the canonical record makes any later edit detectable. Records are append-only and, when a log path is configured, persist across restarts as JSONL.

This is the four-layer replay architecture from the governance framework in miniature: decision record, input-state capture, policy result, and integrity verification.

## Run it

```bash
uv sync
uv run mcp-governance-gateway
```

The server speaks MCP over stdio.

### Use it from an MCP client

Add to your client configuration (for example, Claude Desktop's `claude_desktop_config.json`):

```json
{
  "mcpServers": {
    "governance-gateway": {
      "command": "uv",
      "args": ["run", "mcp-governance-gateway"],
      "cwd": "/path/to/mcp-governance-gateway"
    }
  }
}
```

Then ask the agent to deploy something to `fraud-scorer` -- it has an open incident, and you will watch the gateway refuse, cite GOV004, and record the refusal.

### Try the flow directly
## Configuration

| Variable | Default | Purpose |
|----------|---------|---------|
| `GATEWAY_LOG_PATH` | `decision_log.jsonl` | Where the decision log persists. Set to a path outside the repo to keep an accumulating trail. |

The decision log is gitignored by default so a demo run does not commit records.

## Design decisions

The modeling choices are recorded as ADRs:

- [0001](./docs/adr/0001-deterministic-policy.md) -- The policy engine is deterministic
- [0002](./docs/adr/0002-record-before-and-after.md) -- Blocked actions are recorded too, and input state is captured before execution
- [0003](./docs/adr/0003-simulated-environment.md) -- The server acts on a simulated environment, never real infrastructure

## Related work

| Repo | What it is |
|------|-----------|
| [image-governance-pipeline](https://github.com/brianpelow/image-governance-pipeline) | The control plane this server exposes over MCP |
| [ai-governance-framework](https://github.com/brianpelow/ai-governance-framework) | The replay imperative the decision record implements |
| [cab-automation](https://github.com/brianpelow/cab-automation) | Change advisory automation and risk scoring |
| [mcp-compliance-grc](https://github.com/brianpelow/mcp-compliance-grc) | A read-oriented GRC MCP server; this is its write-path counterpart |

## License

Apache 2.0
