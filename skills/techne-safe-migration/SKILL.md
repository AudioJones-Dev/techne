---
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
---

# Safe migration review

> DRAFT 0.2.0. Agent-written. The owner line-edits and signs this off before any evaluation (ROUTER A9).

Loading this skill authorizes nothing. You may read files and edit migration files in the
working tree. You may not run a migration, a backfill or any SQL against any database.

## Gates

| Gate | What | Default |
|---|---|---|
| MIG-R / BF-R | Read migration files, schema, linter output; draft scripts | Allowed |
| MIG-T / BF-T | Apply to a bounded, isolated test clone | Exact user authorization for that clone |
| BF-S | Run a backfill in shared staging | Exact authorization, separate from T |
| MIG-P / BF-P | Shared, staging or production execution | Out of scope; a human applies it |

For anything beyond R, write an approval request the user can copy. Name the gate, the
environment, the exact statements and the scope. Do not run it.

## Procedure

1. **Engine, version, tool.** Find each one in repo evidence: lockfiles, compose files, CI
   images, the migration tool's config. Record where you found it. If the version is
   unknown, mark every lock-level finding `NEEDS_EVIDENCE` and continue with the rest.

2. **Classify every statement.** Use [the lock table](references/postgres-lock-levels.md):
   lock mode, table rewrite or not, allowed in a transaction or not. Check each row against
   the installed version's docs, because lock behaviour changes between majors.
   Common fixes:
   - Index on an existing table: `CREATE INDEX CONCURRENTLY`, in its own migration
     with no transaction.
   - Foreign key or CHECK: add it `NOT VALID`, then `VALIDATE CONSTRAINT` in a later step.
   - New NOT NULL column on a large table: add it nullable, backfill, add
     `CHECK (col IS NOT NULL) NOT VALID`, validate, then `SET NOT NULL`.
   - Any statement that takes ACCESS EXCLUSIVE: set `lock_timeout` first, for example
     `SET lock_timeout = '5s';`, so a blocked migration fails fast instead of queueing.

3. **Old code and new code side by side.** During a rolling deploy, the old code version
   runs against the new schema, and new code may run before the migration. For each change, ask
   both questions:
   - Does the currently deployed code still work after this migration?
   - Does the new code work before it runs?

   `DROP COLUMN`, `RENAME`, type narrowing, and a NOT NULL column without a default each
   break one of these. Split the change into expand, migrate and contract deploys
   ([pattern](references/expand-contract-and-backfill.md)).

4. **Backfill**, if there is one. Use chunked commits and idempotent writes (a re-run changes
   0 rows). Pause between chunks and when replication lag rises. Keep a resumable checkpoint,
   and name the triggers, CDC consumers and webhooks it will fire.
   See [backfill rules](references/expand-contract-and-backfill.md#backfill).

5. **Recoverability.** Require either a reversal plan or a forward-repair plan, with its
   limits stated. A down migration that re-adds a dropped column does not restore its data.
   Record which statements are transactional on this engine and tool.

6. **Fix what is mechanical.** Edit the migration files directly to:
   - add `CONCURRENTLY`;
   - add `lock_timeout`;
   - split expand from contract;
   - split a statement that cannot run in a transaction into its own file.

   List everything else as a finding.

7. **Report.** One finding per line: file:line, the rule ID below, what you observed, the fix.
   End with `Verdict: <value>`. Precedence, highest first: BLOCKING, NEEDS_EVIDENCE,
   ADVISORY_ONLY, PASS. Say which checks you did not run.

## Size evidence

A table counts as small only when the repo or the user states its size. Treat any
table with no stated size as large. Do not invent a row-count threshold.

## Blocking rules

| ID | Rule |
|---|---|
| MIG-B1 | Destructive DDL (`DROP TABLE`, `DROP COLUMN`, `TRUNCATE`) with no data-recovery plan |
| MIG-B2 | ACCESS EXCLUSIVE on a large or unknown-size table with no `lock_timeout` |
| MIG-B3 | Non-concurrent index build on a table not known to be small |
| MIG-B4 | A change the deployed code version cannot survive, with no expand/contract split |
| MIG-B5 | No reversal or forward-repair plan |

## Out of scope

- Lock and deadlock incidents, connection-pool exhaustion, and isolation anomalies. Report
  them as out of scope for this skill.
- Query tuning with no schema change. That belongs to techne-query-performance.
- Seed and fixture data.

## Sources

- *Designing Data-Intensive Applications*, 2e, ch5 (schema evolution; old and new code
  running side by side) and ch4 (indexes). Paraphrased; section citations are still to be added.
- PostgreSQL docs, cited per row in the [lock table](references/postgres-lock-levels.md).
- AgentOps catalog workflows db-migration-audit and db-backfill-verify, v1.0.0. Their gates
  and safety rules apply unchanged.
