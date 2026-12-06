# Expand/contract, backfill and recoverability

## Expand / migrate / contract

During a rolling deploy, two code versions run against one schema. DDIA 2e ch5 frames this as backward and forward compatibility. Every change must work for both versions. Fowler calls the pattern [ParallelChange](https://martinfowler.com/bliki/ParallelChange.html).

1. **Expand.** Add the new column, table or index, nullable or with a non-volatile default. Old code ignores it.
2. **Migrate.** Deploy code that writes both the old and new shapes. Backfill history (below). Switch reads to the new shape.
3. **Contract.** In a **later, separately authorized** deploy, once no running code reads the old shape, drop or rename it.

**Common splits:**

| Change | Breaks | Split |
|---|---|---|
| `RENAME COLUMN a TO b` | Old code reading `a` | Add `b`, dual-write, backfill, switch reads, drop `a` later |
| `DROP COLUMN a` | Old code reading `a` | Stop reading `a` in one deploy; drop it in a later one |
| New `NOT NULL` column, no default | Old code inserting without it | Add it nullable, backfill, `CHECK ... NOT VALID`, `VALIDATE`, `SET NOT NULL` |
| Narrowing a type | Old code writing wide values | New column of the narrow type, dual-write with validation, switch, drop |

## Backfill

Condensed from agentops-pruning db-backfill-verify 1.0.0, whose gates apply.

**Running a backfill:**
- Running it anywhere needs exact authorization naming the environment, script version, predicate and batch parameters. Drafting it is allowed.
- Use chunked batches with a commit per chunk, never one transaction. Batch sizes such as 1k–10k rows are only starting points: tune them to measured lock time, replication lag and load.
- Make writes idempotent (`UPSERT`, or a guarded `UPDATE ... WHERE NOT applied`), so a second run changes 0 rows.
- Pause between chunks, because long transactions hold snapshots and block vacuum. Also pause when replication lag passes a threshold the owner agreed.
- Checkpoint the last processed key so the job can resume. A tracking table is itself a write under the same gate.
- Identify the external side effects: triggers that call out, CDC consumers, webhooks, search indexers.

**Verification, in the authorized environment:**
- Row counts match.
- Aggregate checksums match.
- A random sample matches field by field.
- A second run changes 0 rows.
- Constraints hold.

## Recoverability

Condensed from db-migration-audit 1.0.0.

- Require a documented reversal **or** a forward-repair plan with stated limits. A down migration alone does not prove recoverability.
- Schema rollback does not undo data loss. Recovering dropped or truncated data depends on backups, retention and point-in-time recovery, and each must be verified separately.
- Record which statements are transactional on the installed engine, and what the migration tool does: one transaction per file, per statement, or none.

| Engine | Points to verify against the installed version |
|---|---|
| PostgreSQL | Most DDL is transactional. `CREATE/DROP INDEX CONCURRENTLY`, `REINDEX CONCURRENTLY`, `VACUUM`, `ALTER SYSTEM` and database/tablespace DDL cannot run in a transaction block. Sequence increments are not rolled back. |
| MySQL / MariaDB | DDL commits implicitly and also commits earlier uncommitted DML. MySQL 8.0's atomic DDL makes a statement crash-safe, not reversible. |
| SQLite | DDL is generally transactional. `ALTER TABLE` support is limited, and `VACUUM` can't run in a transaction. |

Make sure only one migrator runs at a time, using advisory locks or leader election.
