# PostgreSQL DDL lock levels (pilot reference)

These rows were checked on 2026-12-05 against the PostgreSQL **19** documentation (`/docs/current/`).
Re-check them against the **installed** major version before relying on them.

| Statement | Lock | Rewrites table? | In a transaction block? | Source |
|---|---|---|---|---|
| `ALTER TABLE ... ADD COLUMN` | ACCESS EXCLUSIVE (ALTER TABLE's default when no lower lock is stated) | No if the default is non-volatile; yes if it is volatile | Yes | [ALTER TABLE](https://www.postgresql.org/docs/current/sql-altertable.html) |
| `ALTER COLUMN ... TYPE` | ACCESS EXCLUSIVE | Normally yes. No when `USING` leaves values unchanged and the old type is binary-coercible to the new one. Indexes may still be rebuilt, and a collation change forces a rebuild. Column statistics are dropped, so run ANALYZE afterwards | Yes | ALTER TABLE |
| `ALTER COLUMN ... SET NOT NULL` | ACCESS EXCLUSIVE | No, but it scans the whole table. The scan is skipped when a valid `CHECK (col IS NOT NULL)` proves there are no nulls | Yes | ALTER TABLE |
| `ADD CONSTRAINT ... FOREIGN KEY` | SHARE ROW EXCLUSIVE on **both** tables | No | Yes | ALTER TABLE |
| `ADD CONSTRAINT ... NOT VALID` (FK, CHECK, not-null) | as for the constraint type | Skips the scan of existing rows | Yes | ALTER TABLE |
| `VALIDATE CONSTRAINT` | SHARE UPDATE EXCLUSIVE; for an FK, also ROW SHARE on the referenced table | No (it scans) | Yes | ALTER TABLE |
| `RENAME COLUMN`, `RENAME TO` (table) | ACCESS EXCLUSIVE (ALTER TABLE default) | No | Yes | ALTER TABLE |
| `ALTER INDEX ... RENAME` | SHARE UPDATE EXCLUSIVE | No | Yes | [ALTER INDEX](https://www.postgresql.org/docs/current/sql-alterindex.html) |
| `CREATE INDEX` | SHARE: reads continue, writes wait for the whole build | n/a | Yes | [CREATE INDEX](https://www.postgresql.org/docs/current/sql-createindex.html), [Explicit Locking](https://www.postgresql.org/docs/current/explicit-locking.html) |
| `CREATE INDEX CONCURRENTLY` | SHARE UPDATE EXCLUSIVE | n/a | **No** | CREATE INDEX |
| `DROP INDEX CONCURRENTLY` | not stated in the docs | n/a | **No**. One index only, no CASCADE, so an index backing a UNIQUE or PK constraint can't be dropped this way | [DROP INDEX](https://www.postgresql.org/docs/current/sql-dropindex.html) |

**Notes:**
- **Volatile defaults.** `clock_timestamp()` and `random()` are volatile, so they force a rewrite. `now()` / `current_timestamp` are STABLE, so they do not ([function volatility](https://www.postgresql.org/docs/current/xfunc-volatility.html)).
- **Failed concurrent build.** A failed `CREATE INDEX CONCURRENTLY` leaves an INVALID index. That index still adds write overhead and, if it is unique, still enforces uniqueness. Drop it and retry, or run `REINDEX INDEX CONCURRENTLY`.
- **`lock_timeout`** aborts a statement that waits longer than the limit for any one lock acquisition. A bare number means milliseconds, and 0 (the default) means off. Setting it server-wide is not recommended ([client config](https://www.postgresql.org/docs/current/runtime-config-client.html)). Set it per session or per migration instead.

**Not verified:**
- The first PostgreSQL version in which `SET NOT NULL` skips the scan when a valid CHECK exists. The current docs don't give it.
- That a queued ACCESS EXCLUSIVE request blocks later readers. This is widely reported, but the Explicit Locking page doesn't state it. Treat it as an engineering assumption, not a cited fact.
- MySQL and SQLite: no rows yet. Cite that engine's docs for the installed version before giving a lock-level finding.
