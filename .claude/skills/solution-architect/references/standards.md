# Standards and review checklist

Apply these by default. Where the design deviates, say why in the document. The
`architecture-reviewer` subagent checks designs against this list.

## 1. Architecture
- [ ] The simplest style that meets the NFRs: a modular monolith first, then microservices only for
      independent scaling, deployment or team ownership that a requirement names.
- [ ] Clear bounded contexts (DDD); each owns its data. No shared database tables across services.
- [ ] Stateless services (12-factor): configuration from the environment, horizontal scaling.
- [ ] Key decisions recorded as ADRs (context, decision, consequences).
- [ ] Every NFR has a design element that addresses it.

## 2. API design
- [ ] REST resources are plural nouns (`/v1/orders/{id}`), with correct HTTP verbs and status codes.
- [ ] Versioned (`/v1`); backward-compatible changes only within a version.
- [ ] Errors use RFC 9457 Problem Details with a stable `type`.
- [ ] POSTs that create or charge use an `Idempotency-Key`; PUT and DELETE are idempotent.
- [ ] Concurrency is handled with optimistic locking (`version` column, ETag / If-Match where useful).
- [ ] List endpoints paginate (cursor-based for large or changing sets), filter and sort explicitly.
- [ ] Contract-first with OpenAPI 3.1; `traceparent` / correlation id propagated.
- [ ] Async events: versioned schema, at-least-once delivery, idempotent consumers, a DLQ.

## 3. Security (OWASP API Top 10)
- [ ] Authentication via OAuth2 / OIDC, with JWTs validated (issuer, audience, expiry, signature).
- [ ] Authorization at the object level on every request (no IDOR); least-privilege scopes.
- [ ] Input validated at the boundary (Bean Validation); output encoded; parameterized SQL only.
- [ ] Secrets in a vault or secret manager, never in code or config files.
- [ ] PII identified, minimized, encrypted at rest and in transit (TLS 1.2+); retention defined.
- [ ] Rate limiting and payload size limits; audit log for security-relevant actions.

## 4. Data
- [ ] 3NF by default; denormalize only for a named query pattern.
- [ ] Surrogate primary keys (UUID or bigint identity); natural keys enforced with UNIQUE.
- [ ] `created_at`, `updated_at` (`timestamptz`), and `version` on mutable tables.
- [ ] FK constraints, plus an index on every FK and on every hot query path.
- [ ] CHECK constraints for enumerations and states; NOT NULL wherever it applies.
- [ ] Schema changes through versioned migrations (Flyway), expand-then-contract for zero downtime.
- [ ] No dual writes: use the transactional outbox when a DB change must publish an event.
- [ ] Distributed transactions avoided; a saga with compensations where they can't be.

## 5. Resilience
- [ ] Every outbound call has a timeout; retries only for idempotent calls, with backoff and jitter.
- [ ] Circuit breaker and bulkhead on remote dependencies (Resilience4j).
- [ ] Graceful degradation is defined for each dependency outage.
- [ ] Poison messages go to a DLQ, with alerting and a replay procedure.

## 6. Observability and operations
- [ ] Structured JSON logs with traceId; no secrets or PII in logs.
- [ ] Metrics: RED for services (rate, errors, duration), USE for resources; business KPIs.
- [ ] Distributed tracing with OpenTelemetry.
- [ ] Liveness and readiness probes; SLOs and alerts for the NFR targets.

## 7. Java backend (default stack)
- [ ] Java 21, Spring Boot 3.x. Controller -> Service -> Repository, or hexagonal ports and adapters.
- [ ] DTOs separate from JPA entities (MapStruct or records); no entities in API responses.
- [ ] `@Transactional` on service methods only; keep transactions short; no remote calls inside one.
- [ ] A global `@RestControllerAdvice` maps domain exceptions to Problem Details.
- [ ] Testing: JUnit 5 and Mockito for units; Testcontainers for DB and broker integration; contract tests for APIs.

## 8. Agentic / AI components (Python)
- [ ] The LLM is used only where judgement is needed; deterministic logic stays in code.
- [ ] Model output is validated against a schema before use; failures and refusals have a fallback.
- [ ] Tools are least-privilege; a human approves irreversible actions.
- [ ] Prompts are versioned; inputs and outputs logged (with PII redacted) for evaluation.
- [ ] Cost and latency budgets are stated; an eval set exists before production.

## Severity guide for review findings
- **Blocker:** the design is wrong or unsafe: a missing auth check, data loss, an inconsistency
  between files, an NFR not met, or an illegal state transition allowed.
- **Major:** a standard practice is missing that will hurt in production: no idempotency, no index
  for a hot query, no timeout or retry policy, no pagination.
- **Minor:** naming, clarity or completeness of documentation.
