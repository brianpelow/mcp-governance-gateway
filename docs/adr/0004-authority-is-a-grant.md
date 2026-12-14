# 0004. Authority is a grant, and its absence blocks

**Status:** Accepted

## Context

ADR 0001 accepts that a situation no rule anticipates is allowed by default.
That is the right default for what an action does. It is the wrong default for
who authorized it. GOV001 through GOV006 all ask whether the action is safe.
None asks whether the actor was given authority to attempt it, by whom, or
whether that authority is still in force. The `actor` field is a string the
caller supplies.

## Decision

Every write runs under a delegation: a grant from a named human to a specific
actor, covering named action types, held by the service-of-record. The request
names the grant. GOV007 blocks the write unless the grant is on record for
that service, was issued to the requesting actor, names a delegator, covers
the action type, and has not expired.

The caller names a grant and never asserts its validity. Expiry is recorded
state on the grant, like an open incident on a service, so the rule stays a
pure predicate with no wall-clock dependence (ADR 0001).

The grants on a service are part of its snapshot, so every decision record
carries the authority the policy evaluated and the human who delegated it.

## Consequences

**Accepted:** This is a breaking change to the write tools. A request that
names no grant is blocked. Something outside the engine has to flip `expired`.

**Gained:** A decision record now answers who let the agent act, not only what
the agent did. An agent presenting a grant issued to a different actor is
refused and the refusal is recorded.

**Not covered:** Instruction provenance, coordination channels, and behavior
when a task cannot be finished are properties of the grant this rule does not
yet check. Delegation chains are also out of scope: a grant that should narrow
as it passes from one agent to another is not modeled, so GOV007 checks a
single grant from a human to an actor and nothing downstream of it.
