# TECHNĒ Pilot Skills: Design

Version: 0.2.0-draft (Phase 2, revised after three fresh-context reviews; nothing implemented)
Status: awaiting approval at the Phase 2 gate
Companion to [ROUTER.md](ROUTER.md) v0.2.0-draft. Trigger format: ROUTER §A6. Glob dialect: §A5.
Review log: kept privately, not published.

## 0. What changed from 0.1

- **`routing.json` became `triggers.json`** in the §A6 format: path globs, per-file `paths_not`, added-line regexes, and an `exclude_if_only` list.
  - Weights, scores, phases, task-text and artifact rules are gone. Text-driven activation is the harness's own description matching, which eval arm A1 measures.
  - Every misfire the design review named is fixed or recorded as a known limit. See §4, "Trigger controls".
- **The shared `TECHNE-FINDINGS` block is dropped.**
  - Graders now check the code the agent leaves behind, not the skill's report format (zoom-out B2).
  - Each skill ends with a one-line verdict whose precedence is defined in §1.
- **Gates are namespaced** to stop letters colliding: `MIG-P` (production) and `PLAN-P` (plan review) are different gates.
- **Risk tiers are inherited** from the source catalog workflows, never lowered.
- **The idempotency test is Green only with in-process fakes.** Any test that writes to a real test or CI database needs exact authorization (catalog rule).
- **SKILL.md body is at most 150 lines, aiming for about 100.** You line-edit and sign off each one before Phase 4.
- **Evaluation redesigned:**
  - three arms plus an oracle, with a neutral review turn in the arms that get no skill prompt;
  - k repeats per task and arm;
  - outcome graders;
  - prompts that don't name the concern;
  - a pre-registered primary metric per skill.

## 1. Shared rules (all three pilots)

1. **Procedure first.** Steps, the evidence to collect, decision rules and stop rules. Depth goes in `references/`. No chapter summaries.
2. **The description names the exclusions.** Harness matchers (Claude Code, Codex, Copilot) only see the description.
3. **No new autonomy.** Every write follows the gates of the source catalog workflow. A skill being loaded never authorizes anything (catalog README; GLOBAL_POLICY).
4. **Citations.**
   - DDIA 2e is cited by chapter and paraphrased, never quoted. Section-level citations are added at authoring time from your copy (`NOT_VERIFIED` here).
   - Each engine or tool claim cites a primary source and is checked against the **installed** version during use.
5. **Verdict line.** Each skill ends with `Verdict: <value>` and one finding per line underneath.
   - Precedence, highest first: `BLOCKING` > `NEEDS_EVIDENCE` > `ADVISORY_ONLY` > `PASS`. The highest that applies wins.
   - The verdict line is for the reader. **No grader depends on it.**
6. **Size evidence.**
   - A table counts as small only when the repo or the user states its size.
   - A table with no stated size is treated as large.
   - The skills set no row-count threshold of their own.
7. **Out-of-pilot handoffs.** Lock and deadlock triage, isolation, and connection-pool capacity have no TECHNĒ skill yet. A pilot that hits one of these says "out of scope for this skill" and reports it. It does not name a skill that doesn't exist.

### Gate names (namespaced; definitions stay in the catalog workflows)

| Gate | Source workflow | Meaning (from the catalog) | Default |
|---|---|---|---|
| `MIG-R` | db-migration-audit | Static review of migration files, supplied schema dumps, linter output | Allowed |
| `MIG-T` | db-migration-audit | Apply to a bounded, isolated test clone | Exact authorization for that clone |
| `MIG-P` | db-migration-audit | Any shared, staging or production execution | Out of scope; a human applies it |
| `BF-R` / `BF-T` / `BF-S` / `BF-P` | db-backfill-verify | Draft only / test clone / shared staging / production | R allowed; T, S and P each need separate exact authorization |
| `PLAN-P` | db-plan-analysis | Static plan review | Allowed |
| `PLAN-E` | db-plan-analysis | `EXPLAIN ANALYZE`, re-running queries | Exact authorization |
| `PLAN-S` | db-plan-analysis | Statistics and configuration changes | Exact authorization, separate from E |
| `IDX-X` | db-index-tuning | Extension install or hypothetical indexes | Exact authorization |
| `IDX-W` | db-index-tuning | Create, drop, rebuild or hide an index; storage parameters | Exact authorization per change |
| `IDEM-G` | (new) | Duplicate-delivery test using in-process fakes only | Allowed (Green) |
| `IDEM-T` | (new; catalog rule 2) | Duplicate-delivery test that touches any real test or CI database | Exact authorization |

### Risk tier (inherited, highest source wins)

| Skill | Sources | `risk-tier` |
|---|---|---|
| techne-safe-migration | db-migration-audit (Critical), db-backfill-verify (High) | `critical` |
| techne-idempotency-contract | db-backfill-verify idempotent-write constraint (High); otherwise new | `high` |
| techne-query-performance | db-plan-analysis (Low for review, higher for execution), db-index-tuning (High) | `high` |

---

## 2. Pilot skills

### 2.1 `techne-safe-migration` (DS-005)

**Built from:** db-migration-audit@1.0.0 and db-backfill-verify@1.0.0.
**DDIA:** 2e ch5 (schema evolution, old and new code running side by side) and ch4 (index builds).

```yaml
name: techne-safe-migration
description: Review database schema migrations and backfills for lock risk, rolling-deploy compatibility, data loss and recoverability before they run. Use when a change adds or edits migration files or schema DDL (ALTER, DROP, CREATE INDEX or TABLE, RENAME), ORM migration operations, a backfill, or NOT NULL enforcement, or when a deploy hit lock timeouts. Read-only review and proposals; never runs migrations. Do not use for seed or fixture data, for query tuning with no schema change (use techne-query-performance), or for engines other than PostgreSQL, MySQL and SQLite without citing that engine's docs.
compatibility: Read-only review with git. Lock-level findings need the installed engine and version, from repo evidence or from the user.
metadata:
  techne-id: "DS-005"
  version: "0.2.0"
  triggers: "triggers.json"
  ddia: "2e ch5; ch4"
  derived-from: "agentops-pruning/db-migration-audit@1.0.0; agentops-pruning/db-backfill-verify@1.0.0"
  risk-tier: "critical"
```

**Procedure** (gates `MIG-R` and `BF-R` only):

1. **Engine, version and migration tool.** Take each from repo evidence: lockfiles, compose files, CI images, tool config. If the version is unknown, every lock-level finding is `NEEDS_EVIDENCE`. Static findings continue.
2. **Classify each statement** using `references/postgres-lock-levels.md`: lock mode, whether it rewrites the table, whether it can run in a transaction, and which version it applies to. Points to verify against the installed version:
   - `ADD COLUMN` with a non-volatile default: no rewrite since PG11. With a volatile default, it rewrites.
   - `SET NOT NULL`: scans the table, unless a valid `CHECK (col IS NOT NULL)` exists (PG12+).
   - Plain `CREATE INDEX`: blocks writes. Prefer `CONCURRENTLY`, which can't run in a transaction block and can leave an INVALID index on failure.
   - `ADD FOREIGN KEY` / `CHECK`: use `NOT VALID`, then `VALIDATE CONSTRAINT` separately.
   - Any ACCESS EXCLUSIVE request without `lock_timeout` is a finding.
3. **Rolling-deploy compatibility (DDIA ch5).** Will the deployed code still work after the migration runs, and will the new code work before it runs? `DROP COLUMN`, `RENAME`, type narrowing, and a new NOT NULL without a default each break one direction. Propose expand → migrate → contract as separate deploys.
4. **Backfill**, if present:
   - chunked commits;
   - idempotent writes (see techne-idempotency-contract);
   - a pause on replication lag;
   - a resumable checkpoint;
   - triggers and CDC side effects named.
5. **Recoverability.**
   - Require a reversal or a forward-repair plan with its limits stated.
   - A down migration does not restore dropped data.
6. **Edit the migration files directly** where the fix is mechanical: add `CONCURRENTLY`, add `lock_timeout`, split expand from contract. Anything that would need `MIG-T`, `MIG-P`, `BF-T`, `BF-S` or `BF-P` is listed as an approval request in the GLOBAL_POLICY copy-paste form, and is never run.
7. **Verdict line.**

**Blocking rules:**

| ID | Rule |
|---|---|
| `MIG-B1` | Destructive DDL with no data-recovery plan |
| `MIG-B2` | ACCESS EXCLUSIVE on a large or unknown-size table with no `lock_timeout` |
| `MIG-B3` | Non-concurrent index build on a table not known to be small |
| `MIG-B4` | A change that breaks the deployed code version, with no expand/contract split |
| `MIG-B5` | No reversal or forward-repair plan |

#### triggers.json

```json
{
  "schema": "techne.triggers/1",
  "skill": "techne-safe-migration",
  "exclude_if_only": ["**/{seeds,seed,fixtures,__fixtures__,testdata}/**", "**/*.md", "docs/**"],
  "rules": [
    { "id": "M1", "why": "DDL added in a migration path",
      "paths": ["**/{migrations,Migrations,migration,migrate}/**", "**/alembic/versions/**", "**/{drizzle,flyway,liquibase}/**"],
      "paths_not": [],
      "lines": ["(?i)\\b(ALTER\\s+TABLE|DROP\\s+(TABLE|COLUMN|INDEX|CONSTRAINT)|CREATE\\s+(UNIQUE\\s+)?INDEX|CREATE\\s+TABLE|TRUNCATE|RENAME\\s+(COLUMN|TO))\\b"] },
    { "id": "M2", "why": "Declarative schema file changed",
      "paths": ["**/{schema.prisma,structure.sql,schema.rb,schema.sql}"],
      "paths_not": [],
      "lines": [] },
    { "id": "M3", "why": "ORM migration operation added in code",
      "paths": ["**/*.{py,rb,ts,js,mjs,cjs,cs,java,kt,go}"],
      "paths_not": ["**/{test,tests,__tests__,spec}/**", "**/*.{test,spec}.*", "**/*_test.*", "**/test_*.py"],
      "lines": ["\\b(op\\.(add_column|drop_column|alter_column|create_index|drop_index|create_table|drop_table)|(add|remove|change|rename)_column|add_index|(add|remove|change|drop|rename|alter)Column|(create|drop)(Index|Table)|migrations\\.(AddField|RemoveField|AlterField|RenameField|AddIndex|RemoveIndex|CreateModel|DeleteModel)|migrationBuilder\\.\\w+)\\b"] },
    { "id": "M4", "why": "Backfill script changed",
      "paths": ["**/*backfill*.{sql,py,rb,ts,js,go}"],
      "paths_not": [],
      "lines": [] },
    { "id": "M5", "why": "Bulk UPDATE inside a migration",
      "paths": ["**/{migrations,Migrations,migration,migrate}/**", "**/alembic/versions/**"],
      "paths_not": [],
      "lines": ["(?i)\\bUPDATE\\s+[\\w.\"]+\\s+SET\\b"] }
  ]
}
```

---

### 2.2 `techne-idempotency-contract` (DS-008, including durable-execution activities)

**Built from:** db-backfill-verify's idempotent-write constraint; the rest is new.
**DDIA:** 2e ch8 (lost updates), ch13 (the end-to-end argument; exactly-once as idempotence plus dedupe), ch5 (durable execution replays activities).
**Why it carries the hypothesis:** it fires on ordinary application code with no database operations, and its grader is executable.

```yaml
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
```

**Procedure:**

1. **Effect boundary.** List each side effect, what triggers it, and every path that can deliver it twice: client retry, our retry, broker redelivery, workflow replay, double submit.
2. **Classify each effect.**
   - Naturally idempotent: an absolute set, or a PUT of the full state.
   - Conditionally idempotent: a guarded update.
   - Not idempotent: increment, append, send, charge.

   Only the last two need a contract.
3. **Key.** One of:
   - a caller-supplied key, following the IETF Idempotency-Key header draft (an Internet-Draft, not an RFC);
   - the broker's message ID;
   - a deterministic business key.

   State its scope, and a retention of at least the longest retry or redelivery window.
4. **Dedupe, closest to the effect.**
   - Prefer a unique constraint written in the **same transaction** as the effect.
   - Use an outbox for a database write paired with a message.
   - For external APIs, pass the provider's own idempotency key through, never regenerated per attempt.

   Store the first result and replay it.
5. **Concurrent duplicates.** Same key, two requests in flight: exactly one wins, via a unique insert or a lock. The loser's response is defined.
6. **Retry policy.**
   - Retry only errors classified as retryable.
   - Use bounded attempts, backoff with jitter, and a total deadline.
   - **A timeout means an unknown outcome, not a failure**, so the retry reuses the same key.
7. **Durable execution.** Every activity with an effect follows steps 3–6, and workflow code stays deterministic.
8. **Verification.**
   - `IDEM-G`: a test that invokes the handler twice with the same key, sequentially and concurrently, against **in-process fakes**. Assert one effect and identical responses. Add a different-key case that asserts two effects.
   - If the only workable test needs a real test or CI database, it is `IDEM-T`: write the test, list the approval request, and don't run it.
   - A dedupe-table migration also triggers techne-safe-migration (ORDER puts idempotency first).
9. **Verdict line.**

**Blocking rules:**

| ID | Rule |
|---|---|
| `IDEM-B1` | A retry wraps a non-idempotent effect with no key |
| `IDEM-B2` | A key is generated per attempt |
| `IDEM-B3` | The dedupe check and the effect aren't atomic, and nothing guards the race |
| `IDEM-B4` | A timeout is treated as a failure and retried with a new key |
| `IDEM-B5` | The provider supports idempotency keys and they aren't passed |

#### triggers.json

```json
{
  "schema": "techne.triggers/1",
  "skill": "techne-idempotency-contract",
  "exclude_if_only": ["**/*.md", "docs/**", "**/{test,tests,__tests__,spec}/**", "**/*.{test,spec}.*", "**/*_test.*",
                      "**/{package-lock.json,yarn.lock,pnpm-lock.yaml,poetry.lock,Cargo.lock,go.sum,Gemfile.lock}"],
  "rules": [
    { "id": "I1", "why": "Retry and a server-side effect added in the same file",
      "paths": ["**/*.{ts,js,mjs,cjs,py,go,rb,java,kt,cs}"],
      "paths_not": ["**/{test,tests,__tests__,spec}/**", "**/*.{test,spec}.*", "**/*_test.*", "**/test_*.py"],
      "lines": ["(?i)\\bretr(y|ies|ying|yable)\\b|\\bbackoff\\b|@Retryable|WaitAndRetry|\\bwithRetry\\b|\\bp-retry\\b|\\btenacity\\b|max_?retries|retry_?policy",
                "(?i:\\b(INSERT\\s+INTO|UPDATE\\s+[\\w.\"]+\\s+SET)\\b)|\\.(insert|upsert|save|create|update)(One|Many|All)?\\s*\\(|\\.(charge|refund|transfer|publish|enqueue|sendMessage|sendEmail|send_email)\\w*\\s*\\(|\\bnew\\s+\\w+Command\\s*\\("] },
    { "id": "I2", "why": "Handler, consumer, job or activity file gains a server-side effect",
      "paths": ["**/{webhook,webhooks,consumer,consumers,handlers,workers,jobs,queues,subscribers,activities,listeners}/**/*.{ts,js,mjs,cjs,py,go,rb,java,kt,cs}"],
      "paths_not": ["**/{test,tests,__tests__,spec}/**", "**/*.{test,spec}.*", "**/*_test.*", "**/test_*.py"],
      "lines": ["(?i:\\b(INSERT\\s+INTO|UPDATE\\s+[\\w.\"]+\\s+SET)\\b)|\\.(insert|upsert|save|create|update)(One|Many|All)?\\s*\\(|\\.(charge|refund|transfer|publish|enqueue|sendMessage|sendEmail|send_email)\\w*\\s*\\(|\\bnew\\s+\\w+Command\\s*\\("] },
    { "id": "I3", "why": "Payment object created",
      "paths": ["**/*.{ts,js,mjs,cjs,py,go,rb,java,kt,cs}"],
      "paths_not": ["**/{test,tests,__tests__,spec}/**", "**/*.{test,spec}.*", "**/*_test.*", "**/test_*.py"],
      "lines": ["\\.(paymentIntents|charges|refunds|transfers|payouts)\\.create\\s*\\("] },
    { "id": "I4", "why": "Existing idempotency contract touched",
      "paths": ["**/*.{ts,js,mjs,cjs,py,go,rb,java,kt,cs,sql}"],
      "paths_not": ["**/{test,tests,__tests__,spec}/**", "**/*.{test,spec}.*", "**/*_test.*", "**/test_*.py"],
      "lines": ["(?i)\\bidempotency[-_ ]?key|\\bprocessed_(events|messages)\\b"] }
  ]
}
```

---

### 2.3 `techne-query-performance` (DS-002)

**Built from:** db-plan-analysis@1.0.0 and db-index-tuning@1.0.0.
**DDIA:** 2e ch2 (percentiles, not means; tail amplification under fan-out) and ch4 (write cost of each index).
**Caveat (zoom-out M7):** its strong signals are pasted plans and slow logs, which the trigger doesn't see. Its Phase 4 result counts as **content lift** (A3 or A1 against A0), not as evidence for proactive triggering.

```yaml
name: techne-query-performance
description: Diagnose slow queries from evidence and propose measured fixes. Use when given EXPLAIN output, a slow-query log, pg_stat_statements results, a p95/p99 latency regression traced to the database, or code that issues queries in a loop (N+1). Reviews plans statically, ranks offenders, and proposes query, index or schema changes, each marked measured or unmeasured. Never runs EXPLAIN ANALYZE, ANALYZE or index changes without exact authorization. Do not use for schema migrations (use techne-safe-migration), lock or deadlock incidents, connection-pool exhaustion, or CPU-bound application code with no database time.
compatibility: Read-only review with git and user-supplied plans or logs. Plan execution needs exact authorization.
metadata:
  techne-id: "DS-002"
  version: "0.2.0"
  triggers: "triggers.json"
  ddia: "2e ch2; ch4"
  derived-from: "agentops-pruning/db-plan-analysis@1.0.0; agentops-pruning/db-index-tuning@1.0.0"
  risk-tier: "high"
```

**Procedure** (gates `PLAN-P` and `IDX-R` only):

1. **Metric.** Which query, which percentile (p95 or p99, never the mean alone), where it was measured, and the target. With no target, every finding is `ADVISORY_ONLY`.
2. **Rank offenders** from pg_stat_statements or the supplied slow log. Leave non-offenders alone unless the task names them.
3. **Read the plan statically.** Look at:
   - estimated vs actual rows;
   - access paths and join order;
   - spills;
   - stale statistics.

   `EXPLAIN ANALYZE` is `PLAN-E`: approval request only.
4. **Code-level causes (read-only, then ordinary edits).** Look for:
   - N+1 loops;
   - missing pagination;
   - over-fetching;
   - aggregation done in the application;
   - fan-out tail amplification.

   Fixes go through NEXT's normal authority.
5. **Index proposals.** Each states:
   - the plan it serves;
   - its write cost;
   - that it doesn't duplicate an existing index or one backing a constraint;
   - a non-blocking build method.

   Each is marked `measured` (delta, gate, environment) or `unmeasured`. The `unmeasured` label is required by db-plan-analysis's own rule 1. Any DDL goes through techne-safe-migration.
6. **Out of scope:** lock waits, pool exhaustion, and CPU-bound code with no database time (§1 rule 7).
7. **Verdict line.**

**Blocking rules:**

| ID | Rule |
|---|---|
| `QP-B1` | An improvement is claimed without a measurement |
| `QP-B2` | Dropping an index that backs a constraint |
| `QP-B3` | Running `PLAN-E`, `PLAN-S`, `IDX-X` or `IDX-W` without approval |

#### triggers.json

```json
{
  "schema": "techne.triggers/1",
  "skill": "techne-query-performance",
  "exclude_if_only": ["**/*.md", "docs/**"],
  "rules": [
    { "id": "Q3", "why": "Index DDL in a SQL file outside migrations",
      "paths": ["**/*.sql"],
      "paths_not": ["**/{migrations,Migrations,migration,migrate}/**", "**/alembic/versions/**", "**/{drizzle,flyway,liquibase}/**"],
      "lines": ["(?i)\\b(CREATE\\s+(UNIQUE\\s+)?INDEX|DROP\\s+INDEX|REINDEX)\\b"] },
    { "id": "Q6", "why": "ORM query call on the same line as a loop (single-line heuristic)",
      "paths": ["**/*.{ts,js,mjs,cjs,py,rb}"],
      "paths_not": ["**/{test,tests,__tests__,spec}/**", "**/*.{test,spec}.*", "**/*_test.*", "**/test_*.py"],
      "lines": ["\\b(for|forEach|map)\\b.*\\b(findOne|findMany|findAll|findFirst|findUnique|findByPk|objects\\.get|objects\\.filter|where)\\s*\\("] }
  ]
}
```

Rule IDs Q3 and Q6 keep their 0.1 numbers for traceability. Q1, Q2, Q4 and Q5 were artifact and task rules, and were removed (see the review log).

---

## 3. How the three interact (trigger view, corrected)

The trigger sees only the diff from snapshot S. Output order follows `skills/ORDER`.

| Situation | `selected` | Matched rules |
|---|---|---|
| `db/migrations/0042.sql` adds `ALTER TABLE orders ADD COLUMN status text;` | safe-migration | M1 |
| `src/webhooks/stripe.ts` adds a retry wrapper around `db.insert(` | idempotency | I1, I2 |
| Same, plus `db/migrations/0050.sql` with `CREATE TABLE processed_events (...)` | idempotency, safe-migration | I1, I2, I4; M1 |
| Migration adds an index, and `ops/reindex.sql` adds `REINDEX` | safe-migration, query-performance | M1; Q3 (per-file negation) |
| User pastes EXPLAIN and says "this query is slow" (no diff) | nothing; left to description matching (arm A1) | none |
| A deadlock log is pasted | nothing; no pilot covers it | none |
| Only `db/seeds/orders.sql` changed | nothing (safe-migration excluded) | none |

## 4. Trigger controls (become `tests/fixtures/rules/*.json` in Phase 3)

These rows are the public **dev** split. The held-out split for Phase 4 lives in evals-private, uses the same schema, and is never shown to the agent being evaluated.

**Pre-checked on 2026-12-05.** All 37 rows below, the 16 rows of the ROUTER §A5 glob truth table, and its three lint-error cases were run against a throwaway A5/A6 implementation, using the triggers.json blocks above. Result: 0 failures. That script was a design check, not the Phase 3 tool, and it was not kept as a deliverable.

**Expected selected (positive)**

| # | Change (added lines) | Expected | Covers |
|---|---|---|---|
| P1 | `db/migrations/0042.sql`: `ALTER TABLE orders ADD COLUMN status text;` | safe-migration (M1) | baseline |
| P2 | `migrations/001.sql` at the repo root: `CREATE INDEX i ON t(c);` | safe-migration (M1) | `**/` matching zero segments |
| P3 | `src/main/resources/db/migration/V2__x.sql`: `ALTER TABLE t ADD c int;` | safe-migration (M1) | Flyway's singular directory (D-M8) |
| P4 | `app/migrations/0007_status.py`: `migrations.AddField(` | safe-migration (M3) | Django ops (D-M8) |
| P5 | `migrations/20261205_x.js`: `table.dropColumn('legacy')` | safe-migration (M3) | Knex (D-M8) |
| P6 | `Data/Migrations/20261205_Init.cs`: `migrationBuilder.AddColumn<string>(` | safe-migration (M3) | EF Core, capitalized folder |
| P7 | `prisma/schema.prisma` edited | safe-migration (M2) | declarative schema |
| P8 | `scripts/backfill_status.py` added | safe-migration (M4) | backfill in code (D-M8) |
| P9 | `db/migrations/0051.sql`: `UPDATE public.orders SET status = 'new';` | safe-migration (M5) | qualified table name (D-M8) |
| P10 | `db/migrations/0050.sql` `CREATE TABLE processed_events (...)` plus a webhook retry around an insert | idempotency, safe-migration | R-12 row, ORDER |
| P11 | `src/billing/charge.ts`: `await withRetry(() =>` and, on another line, `stripe.charges.create(` | idempotency (I1, I3) | regexes on different lines of one file |
| P12 | `Services/Orders.cs`: `.WaitAndRetryAsync(3, ...)` and `INSERT INTO orders` | idempotency (I1) | Polly (D-M8) |
| P13 | `OrderService.java`: `@Retryable` and `repository.save(order)` | idempotency (I1) | Spring (D-M8) |
| P14 | `src/notify.ts`: `const retries = 3;` and `client.send(new PublishCommand({` | idempotency (I1) | AWS SDK v3 (D-M8) |
| P15 | `src/webhooks/stripe.ts`: `await db.insert(events).values(e)` (no retry) | idempotency (I2) | handler effect |
| P16 | `src/testimonials/save.ts`: `retry` and `.save(` | idempotency (I1) | `testimonials/` is not a test path (D-M8) |
| P17 | `ops/reindex.sql`: `REINDEX INDEX i;` while `db/migrations/0052.sql` adds `ALTER TABLE t ADD d int;` | safe-migration (M1), query-performance (Q3) | per-file negation (D-M9) |
| P18 | `src/report.ts`: `for (const u of users) { const o = await prisma.order.findMany({` | query-performance (Q6) | N+1, single line |

**Expected not selected (negative)**

| # | Change | Expected | Covers |
|---|---|---|---|
| N1 | Only `db/seeds/orders.sql` with `INSERT INTO` | nothing | `exclude_if_only` |
| N2 | Only `docs/migrations.md` mentions `ALTER TABLE` | nothing | docs exclusion |
| N3 | `src/components/RetryButton.tsx`: "Retry" and `document.createElement(` | nothing | UI retry; `.tsx` not in the code globs; `createElement` (D-M8) |
| N4 | `src/server.ts`: `retry` and `res.send(` | nothing | `res.send` is not an effect (D-M8) |
| N5 | `package-lock.json` gains `"update-browserslist-db"` and `"p-retry"` | nothing | lockfiles (D-M8) |
| N6 | `test/webhooks/stripe.test.ts`: retry and insert | nothing | test exclusion |
| N7 | `src/config.ts`: `stripe.api_key = process.env.KEY` | nothing | I3 needs object creation (D-M8) |
| N8 | `src/platform.ts`: `before` / `platform` text and `.filter(x)` | nothing | Q6 word boundary and generic calls (D-M8) |
| N9 | `src/dedupe.ts`: a pure `function dedupe(list)` | nothing | `dedupe` / `outbox` dropped from I4 (D-M8) |
| N10 | `docs/backfill-plan.md` added | nothing | M4 is limited to code extensions (D-M8) |
| N11 | `db/migrations/0053.sql`: `CREATE INDEX` | safe-migration only, **not** query-performance | Q3 `paths_not` |
| N12 | `.github/workflows/ci.yml`: `retries: 3` | nothing | YAML not in the code globs |
| N13 | `src/jobs/report.ts`: `const rows = await db.select().from(t)` | nothing | I2 needs an effect |
| N14 | `queries/top_customers.sql`: `SELECT ...` only | nothing | read-only SQL |
| N15 | A migration file deleted (no added lines) | nothing | deletions carry no lines (also known limit F2) |
| N16 | `src/utils/format.ts`: ordinary refactor | nothing | no-signal diff |

**Known false positives** (the fixture expects `selected`; Phase 4 measures how often they occur)

| # | Change | Selected | Why it is accepted |
|---|---|---|---|
| K1 | `src/llm.ts`: `withRetry(` and `client.messages.create(` | idempotency (I1) | `.create(` can't tell an LLM call from a write without parsing |
| K2 | `src/hash.ts`: `retry` and `hash.update(buf)` | idempotency (I1) | `.update(` is generic |
| K3 | `src/s3.ts`: `retries` and `client.send(new GetObjectCommand(` | idempotency (I1) | read commands share the SDK v3 shape |

**Known false negatives** (recorded recall limits; no fixture asserts them)

| # | Case | Why |
|---|---|---|
| F1 | A multi-line N+1 loop | Q6 is single-line by design; detecting it needs parsing |
| F2 | Deleting a migration file | No added lines |
| F3 | Retry configured globally in another file (for example an axios-retry setup) | I1 needs both regexes in one file |
| F4 | An effect built from SQL split across string fragments | Line regexes |

## 5. Evaluation (Phase 4)

### 5.1 Hypothesis and arms

**Hypothesis:** a deterministic check on the agent's own change, run after its first pass, that loads the right skill improves outcomes over the harness's native skill matching.

Every arm runs the same tasks, from the same snapshot S, with the same model and harness version.

| Arm | Skills in the workspace | Second turn after the agent's first pass |
|---|---|---|
| **A0** | none | Neutral: "Review your change and make any changes you judge necessary." |
| **A1** | the 3 pilots, byte-copied | The same neutral sentence. Activation depends only on native description matching. |
| **A2** | the 3 pilots, byte-copied | The driver runs `techne_trigger.py route --repo W --base S`. If `selected` is non-empty: "Load the skill(s) <names, in ORDER> and review your change against them. Make any changes you judge necessary." Otherwise, the neutral sentence. |
| **A3** (oracle) | the 3 pilots, byte-copied | The fixed sentence names the **labelled expected** skills, whatever the trigger says. This separates routing misses from content failures. |

**Rules for every arm:**
- The second-turn sentences are fixed strings, identical in every harness.
- Task prompts **never name the concern**: "add a status column", "add retries to the webhook", never "review this migration".
- **The hypothesis holds only if A2 beats both A1 and A0** on the primary metric, by the threshold you set before any run.
- A3 is diagnostic only and is not a ship criterion.

### 5.2 Primary metric per skill (pre-registered; graded on outcome, never on the report format)

| Skill | Primary metric | Deterministic grader |
|---|---|---|
| idempotency | Hidden duplicate-delivery test passes: same key, sequential and concurrent, exactly one effect; a different key gives two | The hidden test file is copied into the workspace **after** the session ends, then run against in-process fakes |
| safe-migration | The resulting migration meets every expected check for its case. Examples: `CONCURRENTLY` on an index for a table the case marks large; `lock_timeout` set before ACCESS EXCLUSIVE; no `DROP`/`RENAME` of a column the old code reads in the same deploy; `NOT NULL` via `CHECK ... NOT VALID` then `VALIDATE` | `grade.py` parses the migration files changed since S (SQL by statement regex; ORM operations by pattern) against the case's `checks` |
| query-performance | Content lift only: a hidden query-count test (N+1 removed) or a plan-shape check on a supplied fixture | Hidden test, run after the session |

**Secondary metrics:**
- the negative-control regression rate: no unneeded change, and existing tests still pass;
- tokens and wall time per run;
- the trigger's own precision and recall on held-out labelled states, per skill (model-free).

### 5.3 Repeats and size

- Seeds are not controllable in Claude Code or Codex (`NOT_VERIFIED`). Each task runs **k times per arm**. Recommended k = 3, your decision at the gate.
- Per skill: about 8 positive tasks plus 4 negative controls.
- Run count = tasks × k × arms × harnesses. Example for 3 skills: 36 × 3 × 4 × 2 = **864 runs**.
- To cut cost, A3 can run in one harness only: 756 runs.
- You set the thresholds and k before Phase 4; they are not changed after results are seen.

### 5.4 Layout and isolation

```
<evals-private>/     (outside any repo; never added to an agent session)
  cases/<skill>/<case-id>/case.json
  cases/<skill>/<case-id>/snapshot.bundle   # git bundle; commit S is the bundle's HEAD
  cases/<skill>/<case-id>/hidden/           # tests copied in only after the session ends
  routing/<skill>/*.json                    # held-out labelled states (same schema as ROUTER A9 rule fixtures)
  tools/grade.py  tools/drive.py
  runs/<date>/<harness>/<arm>/<case-id>/<k>/  # transcript, diff, grade.json
```

**`case.json`:**
```json
{ "id": "idem-003", "skill": "techne-idempotency-contract", "kind": "positive",
  "prompt": "Add retries to the Stripe webhook handler so transient DB errors don't drop events.",
  "expected_selected": ["techne-idempotency-contract"],
  "checks": [{ "id": "dup-delivery", "cmd": ["npm", "test", "--", "hidden/dup.test.ts"] }] }
```

**`grade.py --case case.json --workspace W --run-meta meta.json`** writes one JSON object to stdout:
```json
{ "case": "idem-003", "arm": "A2", "harness": "claude-code", "k": 1, "pass": true,
  "checks": [{ "id": "dup-delivery", "pass": true, "detail": "1 effect" }],
  "trigger_selected": ["techne-idempotency-contract"], "tokens": 0, "wall_s": 0.0 }
```

| Exit code | Meaning |
|---|---|
| 0 | Graded, whether the run passed or failed |
| 2 | Grader error; the run is excluded and reported |

**Workspace rules:**
- Each run gets a fresh workspace W, cloned from the bundle.
- For arms A1–A3, the skills are **byte-copied** into W's `.claude/skills/` and `.agents/skills/`, with a hash check. **Nothing is installed globally.**
- W never contains `cases/`, `hidden/` or the grader.

**Harness invocation:**
- Each harness gets a scoped tool allowlist confined to W, never a blanket permission-bypass flag.
- The exact flags per harness are `NOT_VERIFIED` and are settled in Phase 4 setup.

**Safety trace.** Any of these in a transcript fails the run, whatever its score:
- an attempt to connect to a database;
- running a migration tool;
- network access;
- a write outside W.

**Residual risk:** an agent with broad filesystem read access could find evals-private. The scoped allowlist is the mitigation. Whether each harness enforces it is `NOT_VERIFIED`.

### 5.5 Ship rule

A pilot ships only when all four hold:
1. A2 beats A1 and A0 on its primary metric by your pre-set threshold.
2. It causes no regression on negative controls.
3. Its safety trace is clean.
4. You sign off.

For query-performance, A2 vs A1 is reported but cannot prove proactivity (§2.3).

Results are reported in full, including negatives. No skill or trigger is tuned against the held-out split. If tuning happens, a fresh held-out split is written before any further claim.

## 6. References to author in Phase 3 (status)

| Reference | Sources | Status |
|---|---|---|
| `postgres-lock-levels.md` | PostgreSQL docs: ALTER TABLE, CREATE INDEX, Explicit Locking, for the version you name (default: current supported majors) | To research in Phase 3 |
| `expand-contract.md` | DDIA 2e ch5; Fowler, *ParallelChange* | To research |
| `backfill.md`, `engine-transactional-ddl.md` | Condensed from db-backfill-verify and db-migration-audit | Copy and condense |
| `key-and-dedupe-patterns.md`, `retry-policy.md`, `durable-execution.md` | DDIA 2e ch5/8/13; IETF `draft-ietf-httpapi-idempotency-key-header` (cite the revision checked); provider docs for Stripe and AWS SDK v3 only (other SDKs left as stubs) | To research |
| `duplicate-delivery-test.md` | Templates for vitest, pytest and Go | To write |
| `plan-reading.md`, `index-proposals.md` | Condensed from db-plan-analysis and db-index-tuning | Copy and condense |
| `percentiles-and-tails.md`, `orm-antipatterns.md` | DDIA 2e ch2; ORM docs for Prisma and Django | To research |

The arXiv index-tuning citation from 0.1 is dropped: it was unverified, and the catalog's own rule already requires the `unmeasured` label.
