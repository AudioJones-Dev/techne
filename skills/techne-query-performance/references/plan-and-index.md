# Plan reading and index proposals

Condensed from agentops-pruning db-plan-analysis and db-index-tuning (v1.0.0). Their gates apply.

## Reading a plan without executing it (PLAN-P)

- **Inputs:** plan text the user supplies, or static `EXPLAIN` without `ANALYZE` on a target the user named. Prefer the text the user supplies.
- **Estimated vs actual rows.** A large gap on a node points to stale or missing statistics, correlated columns, or a non-sargable predicate. That gap is evidence for a **proposal**. Do not run `ANALYZE` to test it: that is PLAN-S.
- **Access path.** A sequential scan on a large table filtered by a selective predicate points to a missing or unusable index. Check for a function applied to the column, an implicit cast, a leading wildcard in `LIKE '%x'`, or an `OR` across columns.
- **Join order and method.** A nested loop with a large outer side, or a hash join that spills, points to a misestimate upstream.
- **Sorts and hashes that spill to disk:** check `work_mem`. Changing it is a configuration change (PLAN-S).
- **`EXPLAIN ANALYZE` executes the statement.** That includes INSERT, UPDATE, DELETE and DDL, and wrapping it in a rolled-back transaction does not undo triggers, sequence increments or external effects. It is PLAN-E: run it only in an authorized disposable clone.

## Ranking offenders

Rank pg_stat_statements results, or the user's slow log, by total time first, then mean time, then calls. A query with a modest mean but huge call counts often matters most.

## Index proposals (writing any of them is IDX-W)

Every proposal names:
1. the query and plan node it serves;
2. the columns and their order: equality columns first, then range columns, then sort columns;
3. its write cost (each index adds work to every write on the table);
4. that no existing index already covers it (same leading columns and method);
5. that it is not replacing or dropping an index that backs a PK, UNIQUE or FK constraint;
6. a non-blocking build (`CREATE INDEX CONCURRENTLY` on PostgreSQL), with its failure mode: an INVALID index that needs cleanup;
7. the label `measured: <before -> after, gate, environment>` or `unmeasured`.

**Before calling an index "unused":** the evidence must cover a representative workload, including month-end, batch and failover paths. Check when the statistics were last reset. Remember that each replica keeps its own counters. Missing evidence of this kind is a stop condition for proposing a drop.
