---
name: techne-idempotency-contract
description: Make retried, redelivered or replayed server-side operations safe so each logical request has exactly one effect. Use when code adds or changes retries, timeouts, webhook handlers, queue or stream consumers, background jobs, workflow activities, or calls with side effects (payments, email, messaging, external writes). Produces a key-and-dedupe design and a duplicate-delivery test. Do not use for read-only endpoints, pure functions, client-side UI retry buttons, or database lock and deadlock problems.
compatibility: Read-only review plus local tests. Tests that touch a real database need exact authorization.
metadata:
  techne-id: "DS-008"
  version: "0.2.0"
  triggers: "triggers.json"
  ddia: "2e ch8; ch13; ch5"
  derived-from: "agentops-pruning/db-backfill-verify@1.0.0 (idempotent-write constraint only)"
  risk-tier: "high"
---

# Idempotency contract

> DRAFT 0.2.0. Agent-written. The owner line-edits and signs this off before any evaluation (ROUTER A9).

**The goal:** every logical request has exactly one effect, however many times it arrives.
Retries, broker redelivery, workflow replay and double submits all deliver the same
request more than once. Loading this skill authorizes nothing beyond ordinary code edits
and local tests that use in-process fakes.

## Gates

| Gate | What | Default |
|---|---|---|
| IDEM-G | Duplicate-delivery test that uses in-process fakes only | Allowed |
| IDEM-T | Any test that writes to a real test or CI database | Exact user authorization; write the test, list the request, do not run it |

A migration that creates a dedupe table also triggers techne-safe-migration and follows its gates.

## Procedure

1. **Map the effect boundary.** List every side effect on the path: a DB write, an external
   API call, a published message, an email. Next to each, list every way it can be delivered
   twice: client retry, our own retry, broker redelivery, workflow replay, double submit.

2. **Classify each effect.**
   - Naturally idempotent: an absolute set, or a PUT of the full state.
   - Conditionally idempotent: a guarded update such as `WHERE version = n`.
   - Not idempotent: increment, append, send, charge.

   Only the last two need a contract.

3. **Choose the key.** One of:
   - a caller-supplied key, using the `Idempotency-Key` HTTP header convention;
   - the broker's message ID;
   - a deterministic business key, such as the order ID plus the action.

   State its scope (per tenant, per endpoint) and its retention, which must be at least
   the longest retry or redelivery window. Generate the key **once per logical request**,
   before the first attempt, never per attempt.

4. **Put the dedupe as close to the effect as possible.**
   - A database effect: insert the key under a unique constraint **in the same transaction
     as the effect**.
   - A database write plus a message: write both in one transaction using an outbox table.
     A relay publishes the message, and consumers dedupe on its ID.
   - An external API: pass the provider's own idempotency key through, the same value on
     every attempt.

   Store the first result and return it on a replay.
   Details: [patterns](references/patterns.md).

5. **Concurrent duplicates.** When two requests with the same key are in flight, exactly one
   must win, through the unique insert or a row lock. Define what the loser gets: either
   "in progress" (409 or retry-after) or the stored result once it exists.

6. **Retry policy.**
   - Retry only errors classified as retryable.
   - Use bounded attempts, exponential backoff with jitter, and a total deadline.
   - **A timeout is an unknown outcome, not a failure.** The retry must reuse the same key.

7. **Durable execution.** If the code runs inside a workflow engine, every activity with an
   effect follows steps 3–6, because a replay re-executes it. Workflow code itself stays
   deterministic: no clocks, random values or I/O outside activities.

8. **Prove it (IDEM-G).** Add tests that call the handler with the same key twice, once
   sequentially and once concurrently, against in-process fakes. Assert exactly one effect
   and identical responses. Add a different-key case that asserts two effects.
   Templates: [duplicate-delivery tests](references/duplicate-delivery-test.md).
   Run them with the repo's own test command.

9. **Report.** One finding per line: file:line, the rule ID, what you observed, the fix.
   End with `Verdict: <value>`. Precedence, highest first: BLOCKING, NEEDS_EVIDENCE,
   ADVISORY_ONLY, PASS. Name any test you wrote but did not run, and say why.

## Blocking rules

| ID | Rule |
|---|---|
| IDEM-B1 | A retry wraps a non-idempotent effect with no key |
| IDEM-B2 | A key is generated per attempt |
| IDEM-B3 | The dedupe check and the effect are not atomic, and nothing guards the race |
| IDEM-B4 | A timeout is treated as a failure and retried with a new key |
| IDEM-B5 | The provider supports idempotency keys and they are not passed |

## Out of scope

- Read-only endpoints and pure functions.
- Client-side retry buttons with no server effect.
- Lock contention, deadlocks and isolation anomalies. Report them as out of scope for this skill.

## Sources

- *Designing Data-Intensive Applications*, 2e: ch8 (lost updates), ch13 (the end-to-end
  argument; exactly-once as idempotence plus dedupe), ch5 (durable execution). Paraphrased;
  section citations are still to be added.
- IETF `draft-ietf-httpapi-idempotency-key-header`, revision -09 (21 Nov 2026). It is an
  Internet-Draft, not an RFC.
- Provider documentation, cited in [patterns](references/patterns.md).
