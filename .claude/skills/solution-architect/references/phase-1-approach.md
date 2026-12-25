# Phase 1 - Approach: template and quality bar

Write `designs/<slug>/01-approach.md` with exactly these sections, in this order. The validator
checks for the headings marked (required).

```markdown
# <Title> - Solution Approach

## Problem Statement (required)
Two to four sentences: who has the problem, what it is, and what success looks like.

## Requirements (required)
### Functional
- FR1 ...
### Non-Functional
| Attribute | Target | Source (stated / assumed) |
|---|---|---|
| Availability | 99.9% | assumed |
| Latency | p95 < 300 ms for reads | stated |
| Throughput | ... | ... |
| Data retention / compliance | ... | ... |
| Security | ... | ... |

## Assumptions and Constraints (required)
- Tech stack defaults in use (Java 21 / Spring Boot 3 / PostgreSQL, Python for AI parts) unless changed.
- Every assumption the user hasn't confirmed, each on its own line, so the user can correct it.

## Architecture Overview (required)
A Mermaid `flowchart LR` showing components, data stores, external systems and the main
interactions. Label each arrow with sync or async and the protocol (REST, Kafka, ...).

## High-Level Solution Steps (required)
Numbered steps S1, S2, ... Each step has:
- **What:** one or two sentences.
- **Components:** which components are involved.
- **Output:** what exists when the step is done.

The steps describe how the solution works end to end, for example: "S1 Client submits an order ->
S2 Validate and reserve stock -> S3 Take payment -> ...". They are not a project plan.

## Reasoning (required)
Why this approach fits the requirements. Tie each key decision to an FR or NFR, for example:
"A synchronous REST call for payment, because NFR latency p95 < 2 s and the user needs an immediate
answer". Cover at least: architecture style, data store, integration style, consistency model,
and security model.

## Alternatives Considered (required)
| Option | Pros | Cons | Why rejected |
|---|---|---|---|
At least two real alternatives. "Do nothing" or "buy instead of build" counts when relevant.

## Key Decisions (ADR summary)
| ID | Decision | Status |
|---|---|---|
| D1 | ... | Proposed |

## Risks and Mitigations (required)
| Risk | Likelihood | Impact | Mitigation |
|---|---|---|---|

## Open Questions
Questions for the user whose answers could change the design.
```

## Quality bar

- A reader who knows nothing of the conversation understands the solution from this file alone.
- Every NFR target is either stated by the user or marked "assumed".
- The architecture is the simplest one that meets the requirements; any added complexity
  (microservices, event bus, cache, CQRS) is justified by a named requirement.
- Five to twelve solution steps. Fewer usually hides complexity; more usually means the steps are
  too fine-grained for this phase.
