# Key, dedupe and retry patterns

## 1. Unique key in the same transaction as the effect (preferred for DB effects)

```sql
-- one-time schema (a migration: techne-safe-migration gates apply)
CREATE TABLE idempotency_keys (
  scope        text        NOT NULL,          -- e.g. tenant id + endpoint
  key          text        NOT NULL,
  response     jsonb,                          -- NULL while in progress
  created_at   timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (scope, key)
);
```

**Handler, all in one transaction:**
1. `INSERT INTO idempotency_keys(scope, key) VALUES ($1, $2) ON CONFLICT DO NOTHING RETURNING key`.
2. **No row returned:** this is a duplicate. Read `response`. If it is NULL, the first request is still running: return "in progress". Otherwise return the stored response unchanged.
3. **Row returned:** perform the effect, write `response`, then commit.

Because the key insert and the effect commit together, a crash loses both or neither. Expire keys after the longest retry or redelivery window, with a margin.

## 2. Outbox (a DB write plus a message)

1. Write the business row and an `outbox(id, topic, payload)` row in one transaction.
2. A relay publishes the outbox rows and marks them sent.

Delivery is at least once, so consumers dedupe on `id` using pattern 1. Never publish directly inside the request transaction: a rollback can't unsend.

## 3. Provider keys (external APIs)

- Create the key once per logical operation and store it with the operation, before the first attempt. Pass the same value on every retry.
- **Stripe API v1** keeps keys for at least 24 hours. A replay returns the first response's saved status and body, **including 500 errors**. Results are saved only once the endpoint starts executing, so validation failures and concurrent-request conflicts are not saved and can be retried. Reusing a key with different parameters is an error.
- **Stripe API v2** retries try to complete failed work instead of replaying the error. Check which API version the code calls. Source: [Stripe idempotent requests](https://docs.stripe.com/api/idempotent_requests), checked 2026-12-05.
- Any other provider: cite its docs for the installed SDK version before claiming key support.

## 4. HTTP `Idempotency-Key` header

The IETF draft is `draft-ietf-httpapi-idempotency-key-header`, revision -09 (21 Nov 2026). It is an active Internet-Draft on the Standards Track, not an RFC ([datatracker](https://datatracker.ietf.org/doc/draft-ietf-httpapi-idempotency-key-header/)). Treat it as a convention:
- the client generates the key;
- the server scopes and stores it;
- the same key with a different request body is an error.

## 5. Retry policy

- **Classify errors:**
  - retryable: timeouts, connection resets, 429, 503, and 5xx where the provider says retrying is safe;
  - not retryable: 4xx validation and authorization errors.
- Use bounded attempts, exponential backoff with full jitter, and an overall deadline shorter than the caller's.
- **A timeout is an unknown outcome.** The effect may have happened, so retry with the same key, never a new one.
- Retrying inside a transaction that already wrote is a bug: retry the whole unit of work.

## 6. Durable execution

Workflow engines replay workflow code and re-run activities after failures. So:
- every activity with an effect uses patterns 1–3, keyed on the workflow ID plus the activity ID;
- workflow code takes no wall-clock time, random values or I/O except through the engine's APIs;
- check the installed engine's docs for its exact determinism rules.
