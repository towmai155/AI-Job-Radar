# ADR-002: Controlled Plan-and-Execute Agent

## Context

Job-search automation benefits from visible plans and predictable execution. A
generic autonomous loop would make failures and retries difficult to explain.

## Decision

Use a validated Plan-and-Execute design with separate Skill and Tool registries.
Every executor declares its side-effect level, schemas, timeout, and idempotency.
The executor enforces step and failure budgets and stores task, step, and event
records in PostgreSQL.

External actions pause the task and return an action preview. The local API
resumes or rejects the pending action with a simple `confirm: true/false` request.
The Agent uses a deterministic planner and local skills only. Browser adapters
and external side-effect tools are intentionally outside the product scope.

## Consequences

- Plans and execution trajectories can be inspected and replayed from stored
  events.
- A planner cannot silently downgrade the side-effect level declared by a tool.
- Non-idempotent external operations are never automatically retried.
- Phase 2 demonstrates an inspectable local execution flow without contacting
  real hiring platforms.
