# N+1 queries and tail latency

## N+1

**Pattern:** load a list, then query once per item inside the loop. The cost grows with the size of the list, and each round trip adds network latency.

| Stack | N+1 shape | Fix |
|---|---|---|
| Prisma | `for (u of users) await prisma.order.findMany({ where: { userId: u.id } })` | One query: `findMany({ where: { userId: { in: ids } } })`, or `include` on the parent query |
| Django | `for u in users: u.orders.all()` | `prefetch_related("orders")` (many) or `select_related` (FK) |
| Rails | `users.each { \|u\| u.orders.to_a }` | `includes(:orders)` |
| Raw SQL | query per id in a loop | `WHERE id = ANY($1)` or a join |

**Proof (deterministic, no database needed):** a test that counts queries through the ORM's logging or a fake client, and asserts the count stays constant as the list grows. Example: 2 queries for 1 user and still 2 for 50.

## Percentiles, not means (DDIA 2e ch2, paraphrased)

- Report p50, p95 and p99 for the operation under a stated load. A mean hides the slow tail that users feel.
- **Tail amplification:** when one request fans out to many backend calls, its latency is the *slowest* of them. A rare slow call becomes common at the request level. Removing fan-out (batching, or one query instead of N) often helps p99 more than speeding up any single query.
- Compare like with like: same environment, load and cache state. A warm-cache run after a cold one is not an improvement.

**Unmeasured is a valid label.** Say what measurement would settle the question, and which gate it needs.
