# Changelog

## 2026-12-30

### Security
- GitHub Actions are pinned to commit hashes, and workflows run with read-only tokens unless a job needs more.
- The dependency lock file is committed, checked in CI and refreshed.

## [Unreleased]

### Added
- GOV007: every write action requires a live delegation grant held by the
  service-of-record, issued to the requesting actor by a named human and
  covering the action type. The grant state is captured in the decision
  record's input state. See ADR 0004.

### Changed
- Write tools and `evaluate_action` accept `grant_id`. A write that names no
  grant is now blocked, where before it was allowed by default.

## [0.1.0] - 2026-07-19

### Added
- MCP server exposing governed write actions over stdio
- Deterministic policy engine with six named rules (GOV001-GOV006)
- Immutable, hash-sealed decision records for every action attempt
- Append-only decision log with optional JSONL persistence and tamper detection
- Simulated environment seeded with generic regulated-institution services
- Ten MCP tools: reads, dry-run evaluation, three governed write paths, and audit-trail access
- 45 tests, all in-memory with no network
