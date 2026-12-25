# Phase 2 - Design: templates and quality bar

Read the approved `01-approach.md` first. Everything here must trace back to its steps (S1...) and
requirements (FR1...).

---

## 02-sequence.md

```markdown
# Sequence Diagrams

## Flow 1: <name> (covers S1, S2, S3)
<one-line description>

    ```mermaid
    sequenceDiagram
        autonumber
        actor U as User
        participant GW as API Gateway
        participant OS as Order Service
        participant DB as PostgreSQL
        U->>GW: POST /v1/orders (Idempotency-Key)
        GW->>OS: forward + JWT claims
        OS->>DB: BEGIN; insert order (PENDING)
        ...
    ```

**Notes:** transaction boundaries, timeouts, retries and what is asynchronous.

## Failure flow: <name>
The most important failure path, such as a payment timeout or a downstream outage, and how the
system recovers (compensation, retry, DLQ, user-visible error).
```

Rules: one diagram per main flow; show auth, the transaction boundary (`Note over`), and async hops
(`-)` arrows). Use `alt` / `opt` blocks for branches.

---

## 02-apis.md

Start with a summary table, then one section per API.

```markdown
# APIs

| ID | Method | Path | Purpose | Auth / scope | Idempotent | Step |
|---|---|---|---|---|---|---|
| A1 | POST | /v1/orders | Create an order | JWT, orders:write | Yes (Idempotency-Key) | S1 |

## A1 - POST /v1/orders
**Purpose:** ...
**Request:** key fields, with types and validation rules (only the important ones; the full
contract is in 02-openapi.yaml).
**Response:** `201 Created` + `Location` header; body fields.
**High-level logic:**
1. Validate the request (Bean Validation) and the caller's scope.
2. Check the Idempotency-Key; if it was seen before, return the stored response.
3. ...
**Errors:** RFC 9457 Problem Details:
| HTTP | type / code | When |
|---|---|---|
| 400 | validation-error | ... |
| 409 | conflict | ... |
**Non-functional:** rate limit, expected latency, caching, pagination (for list endpoints).
**Events published:** (if any) name, payload summary, delivery guarantee (outbox).
```

Also list the outbound integrations (third-party or internal APIs that this solution calls), with
their timeout, retry and circuit-breaker policy.

---

## 02-openapi.yaml

A valid OpenAPI 3.1 skeleton: `info`, `servers`, `paths` for every API in 02-apis.md, the request
and response schemas under `components/schemas`, a shared `Problem` schema (RFC 9457), and
`securitySchemes` (OAuth2 / bearer JWT). Put `operationId` = the API id plus a verb, for example
`a1CreateOrder`. Examples are welcome but optional.

---

## 02-state.md

For each entity with a lifecycle (order, payment, application, ticket, ...):

```markdown
## <Entity> lifecycle

    ```mermaid
    stateDiagram-v2
        [*] --> PENDING
        PENDING --> CONFIRMED: payment captured
        PENDING --> CANCELLED: timeout 15 min / user cancels
        CONFIRMED --> [*]
    ```

| From | Event / trigger | Guard | To | Side effects |
|---|---|---|---|---|
```

Rules: list every legal transition; any transition not in the table is illegal and the service must
reject it (`409 Conflict`). Name the terminal states. If no entity has a meaningful lifecycle, write
"State diagram: not required" followed by one paragraph explaining why.

---

## 02-database.md

```markdown
# Database Design

    ```mermaid
    erDiagram
        CUSTOMER ||--o{ ORDERS : places
        ORDERS ||--|{ ORDER_ITEM : contains
    ```

## Table: orders
**Purpose:** ...
| Column | Type | Null | Default | Constraint / notes |
|---|---|---|---|---|
| id | uuid | no | gen_random_uuid() | PK |
| customer_id | uuid | no | | FK -> customer(id) |
| status | varchar(20) | no | 'PENDING' | CHECK in (state list from 02-state.md) |
| version | bigint | no | 0 | optimistic locking |
| created_at | timestamptz | no | now() | |
| updated_at | timestamptz | no | now() | |

**Indexes:** `ix_orders_customer_id_created_at (customer_id, created_at desc)`, for the query "list
my orders".
**Access patterns:** which API reads or writes it.
**Retention / PII:** ...

## Data integrity and consistency
Transactions, the outbox table (if events are published), idempotency-key storage, and soft delete
versus hard delete.
```

---

## 02-schema.sql

PostgreSQL DDL that matches 02-database.md exactly, written as a Flyway migration (`V1__init.sql`
content): `CREATE TABLE` with PK, FK, CHECK and UNIQUE constraints, then `CREATE INDEX`. Use
`snake_case`, plural or singular table names consistently, and `timestamptz` for times.

## Quality bar for Phase 2

- Every Phase 1 step is covered by at least one sequence diagram or API.
- Every API in 02-apis.md is in 02-openapi.yaml, with the same path and method.
- Every state in 02-state.md appears in the matching CHECK constraint in 02-schema.sql.
- Every foreign key has an index; every list endpoint has an index that supports its sort order.
- Every POST that creates something or moves money has an idempotency strategy.
