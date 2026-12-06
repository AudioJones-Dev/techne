---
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
---

# Query performance

> DRAFT 0.2.0. Agent-written. The owner line-edits and signs this off before any evaluation (ROUTER A9).

Loading this skill authorizes nothing. You may read plans, logs and code, and you may edit
application code. You may not execute statements, change statistics or touch indexes in
any database.

## Gates

| Gate | What | Default |
|---|---|---|
| PLAN-P / IDX-R | Read user-supplied plans and logs; static `EXPLAIN` on a target the user named | Allowed |
| PLAN-E | `EXPLAIN ANALYZE`, or re-running queries (this **executes** the statement) | Exact authorization naming environment, statement and parameters |
| PLAN-S | `ANALYZE`, statistics targets, planner settings | Exact authorization, separate from E |
| IDX-X | Extensions (such as hypopg) or hypothetical indexes | Exact authorization |
| IDX-W | Create, drop, rebuild or hide an index; storage parameters | Exact authorization per change |

For anything beyond the first row, write a copyable approval request. Do not run it.

## Procedure

1. **State the metric.** Name the query or endpoint and the percentile (p95 or p99, never
   the mean alone). Say where it was measured, and the target. With no target, every finding
   is `ADVISORY_ONLY`.

2. **Rank the offenders.** Use pg_stat_statements output or the slow log the user supplies,
   ranked by total time, then mean time, then calls. Leave non-offenders alone unless the
   task names them.

3. **Read the plan statically.** Check [plan reading](references/plan-and-index.md):
   - estimated against actual rows, where actuals were supplied;
   - access paths and join order;
   - sorts and hashes spilling to disk;
   - signs of stale statistics.

   Each hypothesis says which gate the experiment that tests it would need.

4. **Look for code-level causes.** You may fix these as ordinary code edits:
   - queries in a loop (N+1): replace with one batched query or an eager load;
   - missing pagination, `SELECT *` on wide rows, aggregation done in application code;
   - fan-out, where one request waits on many queries, so its latency follows the slowest
     of them (DDIA ch2). See [N+1 and tail latency](references/n-plus-one-and-tails.md).

5. **Propose indexes.** Each proposal states:
   - the plan it serves;
   - its write cost, since every index slows writes to the table;
   - that it doesn't duplicate an existing index or one that backs a constraint;
   - a non-blocking build method.

   Any DDL goes through techne-safe-migration.

6. **Label every proposal** either `measured: <before -> after, gate, environment>` or
   `unmeasured`. The catalog's own rule requires this. Never claim an improvement you
   did not measure.

7. **Report.** One finding per line: where, the rule ID, what you observed, the fix, and
   measured or unmeasured. End with `Verdict: <value>`. Precedence, highest first: BLOCKING,
   NEEDS_EVIDENCE, ADVISORY_ONLY, PASS. Say which checks you did not run.

## Blocking rules

| ID | Rule |
|---|---|
| QP-B1 | An improvement is claimed without a measurement |
| QP-B2 | A recommendation drops an index that backs a PK, UNIQUE or FK constraint |
| QP-B3 | A recommendation runs PLAN-E, PLAN-S, IDX-X or IDX-W without approval |

## Out of scope

- Lock waits and deadlocks, connection-pool exhaustion, and CPU-bound code that spends no
  time in the database. Report them as out of scope for this skill.
- Schema migrations. These belong to techne-safe-migration.

## Sources

- *Designing Data-Intensive Applications*, 2e: ch2 (percentiles, tail-latency amplification),
  ch4 (index structures and write cost). Paraphrased; section citations are still to be added.
- AgentOps catalog workflows db-plan-analysis and db-index-tuning, v1.0.0. Their gates and
  safety rules apply unchanged.
