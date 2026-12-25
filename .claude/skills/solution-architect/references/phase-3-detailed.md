# Phase 3 - Detailed design: templates and quality bar

Read the approved Phase 1 and Phase 2 files first. Phase 3 adds no new components, APIs, tables or
states. If you find one is missing, stop: tell the user and reopen Phase 2 with `ds revise`.

---

## 03-flowcharts.md

One flowchart per Phase 1 step (S1...) and one per API (A1...). A step and an API that are the same
flow may share one chart; say so in its heading.

```markdown
# Detailed Flowcharts

## A1 - POST /v1/orders (S1, S2)

    ```mermaid
    flowchart TD
        start([Request received]) --> auth{JWT valid and scope orders:write?}
        auth -- no --> e401[/401 or 403 Problem Details/]
        auth -- yes --> val{Request valid?}
        val -- no --> e400[/400 validation-error/]
        val -- yes --> idem{Idempotency-Key seen?}
        idem -- yes --> replay[/Return stored response/]
        idem -- no --> tx[[BEGIN transaction]]
        tx --> ins[Insert order PENDING + outbox event]
        ins --> commit[[COMMIT]]
        commit --> r201[/201 Created/]
        ins -- DB error --> rb[[ROLLBACK]] --> e500[/500 internal-error, logged with traceId/]
    ```

**Decision notes:** why each branch exists, timeouts, the retry policy, and which steps are inside the
transaction.
```

Conventions: `([ ])` start and end, `{ }` decision, `[[ ]]` transaction or external boundary,
`[/ /]` response or output. Every decision has both branches. Every external call shows its
timeout and failure branch.

---

## 03-pseudocode.md

One section per API and per non-API step (scheduled jobs, consumers, AI or agentic components).
Backend code is Java-flavoured pseudo code; agentic or AI components are Python-flavoured.
Pseudo code shows intent and structure; it is not code that compiles.

```markdown
# Pseudo Code

## Conventions
- Layers: Controller -> Service (transactions, business rules) -> Repository / Client.
- Errors: domain exceptions, mapped to RFC 9457 by a global exception handler.
- Logging: structured, with traceId; never log secrets or PII.

## A1 - POST /v1/orders

### Controller
    @PostMapping("/v1/orders")
    createOrder(@Valid CreateOrderRequest req, @Header("Idempotency-Key") key, Jwt principal):
        requireScope(principal, "orders:write")
        result = orderService.createOrder(req, key, principal.customerId)
        return 201 Created, Location: /v1/orders/{result.id}, body: OrderResponse.from(result)

### Service
    @Transactional
    createOrder(req, key, customerId):
        existing = idempotencyRepo.find(key, customerId)
        if existing: return existing.response          // replay, no side effects
        for item in req.items:
            product = productRepo.findById(item.productId) or throw NotFound("product")
            ...
        order = Order.newPending(customerId, items)    // invariant checks inside the aggregate
        orderRepo.save(order)
        outboxRepo.save(OrderCreatedEvent(order))      // same transaction: no dual write
        idempotencyRepo.save(key, customerId, response)
        log.info("order.created", orderId=order.id)
        return order

### Repository / integration
    Key queries (SQL or JPA) and outbound client calls, with timeout, retry and circuit breaker.

### Edge cases handled
- A duplicate request with the same key returns the original response.
- A concurrent update raises an optimistic-lock failure and returns 409.
- ...
```

For an agentic or AI component, show: the model call and its prompt inputs, the tool definitions,
how output is validated (a schema), the fallback when the model fails or refuses, and what is
logged for evaluation.

## Quality bar for Phase 3

- Every API from 02-apis.md and every Phase 1 step has a flowchart and a pseudo-code section.
- Pseudo code uses exactly the names in 02-apis.md, 02-database.md and 02-state.md.
- State transitions in pseudo code go through one guarded method, such as `order.transitionTo(...)`,
  that enforces the table in 02-state.md.
- Transaction boundaries, the idempotency check, authorization, and error mapping are visible in
  every write path.
