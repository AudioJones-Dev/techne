# TECHNĒ Trigger and Router: Specification

Version: 0.2.0-draft (Phase 2, revised after three fresh-context reviews; nothing implemented)
Status: awaiting approval at the Phase 2 gate
Review log: kept privately, not published.

## 0. What changed from 0.1 and why

The reviews found three things:
1. The 0.1 evaluation **could not test the hypothesis**. It compared "skill" with "no skill", which measures skill content, not proactive triggering.
2. 0.1 built machinery the pilot never exercises: autopilot, NEXT integration, receipts and replay, registry digests, projections, weighted scoring.
3. What remained was **not specified well enough to build**: the glob dialect, the git commands, the CLI, and the output formats.

So this version splits into two parts:

- **Part A: Pilot trigger (built in Phase 3).** The smallest mechanism that tests the hypothesis: *a deterministic check on the agent's own change, run after its first pass, that loads the right skill, improves outcomes over the harness's native skill matching.* Every part is specified here to buildable detail.
- **Part B: Deferred (not built until Phase 4 shows lift).** Autopilot, NEXT 1.3.0 integration, receipts and replay, the registry build, projections, and the manual protocol. The 0.1 design is kept in summary, with **each review blocker recorded as a precondition** for reviving it.

---

# Part A: Pilot trigger

## A1. Invariants

1. **Read-only.**
   - All git calls run with `GIT_OPTIONAL_LOCKS=0` and `GIT_NO_LAZY_FETCH=1` (no object fetch in partial clones).
   - The script never writes a file and never opens a socket. Output goes to stdout only.
2. **Deterministic.** The output is a pure function of the git object state (the commit `base` plus the working tree) and the rules directory. It is independent of user git config, OS line endings and path order.
3. **No model calls.**
4. **Selecting is not authorizing.** A selected skill is *loaded and read*. Every action it proposes stays under:
   - NEXT's authority matrix;
   - the skill's own gates (for DB-derived skills, the catalog rule that every write needs exact user authorization);
   - GLOBAL_POLICY.
5. **At most 3 skills.** With 3 pilot skills this limit can't bind. It is kept as an assertion.

## A2. Layout

```
techne/                              # repo location: decision at gate (§A9)
  skills/
    ORDER                            # one skill name per line; fixed output order
    techne-idempotency-contract/  { SKILL.md, triggers.json, references/ }
    techne-safe-migration/        { SKILL.md, triggers.json, references/ }
    techne-query-performance/     { SKILL.md, triggers.json, references/ }
  tools/
    techne_trigger.py                # Python >= 3.10, stdlib only, single file
    lint.py                          # SKILL.md + triggers.json validation
  tests/
    test_glob.py  test_rules.py  test_state.py  test_lint.py      # unittest (stdlib)
    fixtures/rules/*.json            # state+expected pairs (A8)
    fixtures/repos/*.sh              # scripts that build fixture git repos at test time
```

The Agent Skills spec makes `metadata` a string-to-string map (verified at agentskills.io/specification, 2026-12-05), so the rules can't go in it. They live in `triggers.json`, which harnesses ignore. SKILL.md `metadata` carries only string fields: `techne-id`, `version`, `triggers: "triggers.json"`, `ddia`, `derived-from`, `risk-tier`.

## A3. CLI

```
techne_trigger.py state --repo PATH --base REV
techne_trigger.py route --rules DIR (--state FILE | --repo PATH --base REV)
```

- `--repo` is required for `state`. The script never uses the cwd implicitly.
- `--base` is any revision that resolves to a commit. In the eval driver it is the **snapshot commit S the task started from**, so the diff is exactly the agent's own change (review finding B2).
- `--rules` is the `skills/` directory. It contains `ORDER` and one folder per skill.

| Exit code | Meaning |
|---|---|
| 0 | Success, including "zero skills selected" |
| 2 | Invalid input: bad arguments, an unreadable or invalid rules file, or invalid state JSON |
| 3 | Git error: git not on PATH, not a repository, base doesn't resolve, unborn HEAD, or a missing object (partial clone) |

**Errors** go to stderr as exactly one line: `techne-trigger: error: <code>: <message>`. Codes are `usage`, `rules`, `state`, `git-missing`, `not-a-repo`, `bad-base` and `git`. Nothing is written to stdout on error.

**JSON output** is written as `json.dumps(obj, sort_keys=True, ensure_ascii=False, separators=(",", ":")) + "\n"`, UTF-8.

## A4. State derivation (`state` subcommand)

All commands run from `--repo` with `-c core.quotepath=off -c core.autocrlf=false -c core.safecrlf=false` and the environment from A1.

1. **Repo check:** `git rev-parse --is-inside-work-tree` must print `true`, otherwise exit 3 `not-a-repo`.
2. **Base:** `git rev-parse --verify --end-of-options <base>^{commit}` gives `base_sha`. Failure means exit 3 `bad-base`.
3. **Tracked changes** (working tree against base, which covers committed, staged and unstaged changes in one diff, with no ambiguity about lines that were added and later removed):
   `git diff -z --name-only --no-renames --ignore-submodules=all <base_sha> --`
   - Output is NUL-separated paths.
   - **Deleted files are included** in `paths` and have no added lines.
   - Renames show up as a delete plus an add, because of `--no-renames`.
4. **Untracked files:** `git ls-files -z --others --exclude-standard` gives every file individually, never a collapsed directory.
5. `paths` is the union of steps 3 and 4, de-duplicated, sorted by Python's string order on the decoded path.
6. **Added lines, per path, in sorted order.**
   - Tracked paths: `git diff -U0 --no-color --no-renames --no-ext-diff --no-textconv --ignore-submodules=all <base_sha> -- <path>`. Keep lines that start with `+` and not `+++ `, and strip the leading `+`.
     - If the output contains `Binary files ` on a line that starts the hunk header region, the path has zero lines.
     - Deleted files and mode-only changes also yield zero lines.
   - Untracked paths: read the file's bytes. If a NUL byte appears in the first 8,000 bytes, treat it as binary with zero lines. Otherwise every line counts as added. Symlinks are not followed: the added line is the link target text, read via `os.readlink`.
7. **Decoding:** bytes are decoded as UTF-8 with `errors="replace"`, split on `\n`, and stripped of one trailing `\r` per line.
8. **Caps**, applied in sorted path order (characters are counted after decoding):

   | Cap | Behavior |
   |---|---|
   | 2,000 characters per line | The line is cut |
   | 5,000 lines per path | Further lines in that path are dropped |
   | 50,000 lines in total | Every later path keeps its entry in `paths` but has zero lines |

   Any cap sets `truncated: true`.

**State output** (`techne.state/1`):
```json
{"added":{"db/migrations/0042.sql":["ALTER TABLE orders ADD COLUMN status text;"]},
 "base":"<40-hex sha>","paths":["db/migrations/0042.sql","src/app.ts"],
 "schema":"techne.state/1","truncated":false}
```
Paths with zero added lines appear in `paths` and not in `added`.

## A5. Glob dialect (hand-translated to regex; stdlib `fnmatch` is not used)

Paths are repo-relative, separated by `/`, and **matched case-sensitively, exactly as git prints them**. The filesystem is never consulted, so Windows case-insensitivity doesn't apply.

| Token | Meaning | Regex |
|---|---|---|
| literal | itself (escape `.` and other regex metacharacters) | `re.escape` |
| `*` | any run of characters except `/` | `[^/]*` |
| `?` | one character except `/` | `[^/]` |
| `**/` at start | zero or more leading segments | `(?:[^/]+/)*` |
| `/**/` in middle | one `/`, then zero or more segments | `/(?:[^/]+/)*` |
| `/**` at end | one or more trailing segments | `/.+` |
| `**` as the whole pattern | any path | `.+` |
| `{a,b,c}` | alternation; alternatives may contain `/`, `*` and `?`; **no nesting** | `(?:A\|B\|C)` |
| `\x` | literal `x` | `re.escape(x)` |

- Anything else that uses `**` (for example `a**b` or `**x`) is a lint error, and so are nested braces and character classes `[...]`.
- The pattern compiles to `re.compile(r"\A" + body + r"\Z")` and is tested with `fullmatch`.

**Truth table** (these rows become `test_glob.py`):

| Pattern | Path | Match |
|---|---|---|
| `**/migrations/**` | `migrations/001.sql` | yes |
| `**/migrations/**` | `db/migrations/001.sql` | yes |
| `**/migrations/**` | `db/migrations` | no |
| `docs/**` | `docs` | no |
| `docs/**` | `docs/a/b.md` | yes |
| `*.sql` | `a/b.sql` | no |
| `**/*.sql` | `b.sql` | yes |
| `**/{alembic/versions,db/migrate}/**` | `alembic/versions/x.py` | yes |
| `**/{alembic/versions,db/migrate}/**` | `svc/db/migrate/x.rb` | yes |
| `**/*.{test,spec}.*` | `src/a.test.ts` | yes |
| `**/*.{test,spec}.*` | `src/latest.ts` | no |
| `**/{test,tests}/**` | `testimonials/a.ts` | no |
| `**/Migrations/**` | `db/migrations/x.sql` | no |
| `**/*backfill*.sql` | `scripts/run_backfill_2.sql` | yes |
| `a\{b\}.txt` | `a{b}.txt` | yes |
| `**` | `x/y` | yes |

## A6. Trigger rules (`techne.triggers/1`, one file per skill)

The example below is illustrative. The authoritative pilot files are in PILOT-SKILLS.md §2, and were pre-checked against the controls in §4.

```json
{
  "schema": "techne.triggers/1",
  "skill": "techne-safe-migration",
  "exclude_if_only": ["**/{seeds,seed,fixtures,__fixtures__,testdata}/**", "**/*.md", "docs/**"],
  "rules": [
    { "id": "M1", "why": "DDL in a migration file",
      "paths": ["**/{migrations,migration,migrate}/**"],
      "paths_not": [],
      "lines": ["(?i)\\b(ALTER\\s+TABLE|DROP\\s+(TABLE|COLUMN|INDEX)|CREATE\\s+(UNIQUE\\s+)?INDEX)\\b"] }
  ]
}
```

| Field | Type | Meaning |
|---|---|---|
| `skill` | string | Must equal the folder name and the SKILL.md `name` |
| `exclude_if_only` | list of globs, may be empty | If `paths` is non-empty and **every** path matches at least one glob, the skill is excluded |
| `rules[].id` | `^[A-Z][0-9]+$`, unique per file | Reported in the output |
| `rules[].paths` | list of globs; empty means `["**"]` | — |
| `rules[].paths_not` | list of globs, may be empty | Negation **per file**: replaces 0.1's whole-diff `not` (review finding M9) |
| `rules[].lines` | list of regexes, may be empty | Empty means a path match alone triggers the rule |

**A rule matches** when there is a path P in `paths` such that:
- P matches some glob in `rules[].paths`;
- P matches no glob in `paths_not`;
- **every** regex in `lines` finds a match (`re.search`, no implicit flags) on **some** added line of P. The regexes may match different lines of the same file.

That last condition is the only correlation the grammar has. It covers the "retry and a side effect in the same file" case without a separate `same_file` operator.

**A skill is selected** when it is not excluded and at least one rule matches. There are no weights and no scores: with 3 skills, an any-match plus recorded rule IDs gives everything Phase 4 measures (per-rule precision and recall).

**Regex rules:**
- Python `re` syntax, run with `re.search`.
- Flags only inline, either global `(?i)` or scoped `(?i:...)`.
- No atomic groups or possessive quantifiers (they fail on 3.10).
- `lint.py` compiles every pattern on the interpreter it runs on, and CI runs lint on 3.10.
- **ReDoS:** patterns are written by the library author, not users, and lines are capped at 2,000 characters. That bounds worst-case backtracking. Accepted risk; there is no structural lint.

## A7. Route output (`route` subcommand; `techne.trigger-result/1`)

```json
{"base":"<sha>","excluded":["techne-query-performance"],
 "matched":{"techne-safe-migration":["M1","M3"]},
 "paths_count":4,"schema":"techne.trigger-result/1",
 "selected":["techne-safe-migration"],"truncated":false}
```

- `selected` follows the order of the lines in `skills/ORDER`. Pilot order:
  1. `techne-idempotency-contract`
  2. `techne-safe-migration`
  3. `techne-query-performance`

  The idempotency design comes before the migration that creates its dedupe table.
- `matched` lists, for each selected skill, the IDs of its rules that matched, sorted. Excluded skills appear only in `excluded`, sorted.
- `route --state FILE` and `route --repo ... --base ...` on the same repository state must produce byte-identical output. A test enforces this.

## A8. Lint (`lint.py DIR`)

**Output and exit codes:**
- Exit 0 when the directory is clean.
- Exit 1 when it finds errors, printed one per line as `<path>: <rule>: <message>`, sorted.
- Exit 2 on a usage error.

**Rules:**
- **SKILL.md frontmatter** parses as YAML-subset key/value with a nested `metadata` map. A minimal stdlib parser covers the fixed shape (scalars, the `>-`/`|` folded forms, and a one-level map). Any other construct is an error.
- **`name`:** matches `^[a-z0-9]+(-[a-z0-9]+)*$`, is at most 64 characters, and equals the folder name.
- **Other frontmatter fields:**
  - `description` is 1–1,024 characters;
  - `compatibility`, if present, is 1–500 characters;
  - every `metadata` value is a string;
  - `metadata.triggers` equals `triggers.json`.
- **Body length:** the SKILL.md body is **at most 150 lines**. The original prompt allowed 500, but the evidence favours compact skills.
- **Links:** every relative link in SKILL.md points to a file that exists.
- **`triggers.json`:**
  - only known keys at every level;
  - types as in A6;
  - `schema` is exactly `techne.triggers/1`;
  - `skill` matches the folder;
  - rule IDs are unique and well-formed;
  - every glob parses under A5;
  - every regex compiles.
- **`ORDER`:** lists every skill folder exactly once.

## A9. Tests and acceptance for Phase 3 (pilot trigger only)

| Deliverable | Acceptance |
|---|---|
| `techne_trigger.py` | `python -m unittest` passes on Python 3.10 and 3.12, on Windows **and** Linux |
| Glob | All 16 truth-table rows (A5) pass, plus lint-error cases for `a**b`, nested braces and `[ab]` |
| State | Fixture repos built by script cover: added, modified, deleted, a rename (seen as delete plus add), a binary file, a CRLF file, a non-ASCII path, an untracked file in a new directory, a symlink, a submodule (ignored), not-a-repo (exit 3), a bad base (exit 3) and the caps (`truncated`). Expected state JSON is compared byte for byte. |
| Determinism | The same fixture state under `core.autocrlf=true` and `status.showUntrackedFiles=normal` user config, and with path order shuffled in `--state` input, gives identical output |
| Read-only | Every test runs the script on a copy whose files are marked read-only. A stdlib `socket.socket` monkeypatch raises on any use. Before and after each run, the test checks that `git status --porcelain` and the `.git` directory's file list and mtimes are unchanged. |
| Rules | `fixtures/rules/*.json` holds `{ "id", "state": {...}, "expected": {...route output...} }`. It has at least 15 positive and 15 negative cases across the three skills, including every misfire the design review named (PILOT-SKILLS.md, "Trigger controls"). |
| Lint | Exits 0 on the three pilots. Each lint rule has one failing fixture. |
| Skills | Each SKILL.md is at most 150 body lines, every linked reference exists, and **you have line-edited and signed off each SKILL.md before Phase 4** (SkillsBench found that agent-written skills hurt). |

**Location (decision at gate).** Recommendation:
- **`techne`** (this repo) as a new local repo. The AgentOps vault stays untouched, so no change to a registered skill is needed.
- Evals go in `<evals-private>`, a private folder outside any repo and never added to an agent session.
- Under GLOBAL_POLICY, Phase 3 starts by re-reading status and registering the session and the new project with the coordinator.

---

# Part B: Deferred (specified in outline, not built)

Each item revives only after Phase 4 shows that A2 (the trigger arm) beats both A1 and A0 (PILOT-SKILLS.md §Evaluation). **Each revival must first clear the preconditions listed with it.** The conditions come from the design review (D) and the readiness review (R).

| Deferred item | 0.1 intent | Preconditions before revival |
|---|---|---|
| **NEXT 1.3.0 route point B** (proactive review inside NEXT) | Re-route after the unit's change; selected `review` skills join validation | **D-B2:** route on the unit's own delta (pre-unit snapshot), never on the whole branch; run every selected review skill, not only newly selected ones. **D-M5:** run B once, read-only; fixes become a new unit; map review outcomes to NEXT Decisions explicitly. A selected skill whose trigger implies a Yellow action (a migration) makes the unit Yellow. |
| **NEXT 1.3.0 route point A** | Route skills before the unit from task text | **Zoom-out M2:** A routes nothing in the proactive cases, so prove value before building. **D-M4:** `unrouted_nontrivial` is advisory only, never a Yellow trigger. State explicitly that A runs after the candidate is chosen, which changes NEXT's selection order. |
| **Autopilot `NEXT AUTO`** | An outside driver chains fresh NEXT invocations; Green only; budgeted | **D-B1:** NEXT gets a **machine-readable receipt** (schema plus closed enums) first. A distinct `AUTO-UNIT` mode stops at the first Yellow, with no evidence-resolution path. The loop halts on `router: NOT_FOUND`, on a missing receipt and on a manual receipt. Permission-bypass flags in `claude -p` / `codex exec` are forbidden. **D-M11:** drop in-session mode; amend invariant 4, invariant 6 *and* `skill-routing.md` step 6 together. AgentOps: re-read status before each unit; an unresolved host hold of unknown applicability halts. The DB catalog rule stays absolute: DB-derived skills run gate R only. |
| Receipts and replay | Replayable routing receipt | **D-M1:** the digest excludes the timestamp; a `state` subcommand exists (done in Part A); artifact text is redacted to digests; Python and Unicode versions are recorded. |
| Registry build and digest, `project.py` | Generated registry; sync into harness directories | **R-5 / R-7:** a full schema and digest procedure. Projection is a byte copy with a parity check, never a content rewrite (that rewrite caused the NEXT mirror drift found in Phase 1), dry-run by default, and installing into `~/.claude/skills` or `~/.agents/skills` needs your separate authorization. |
| Weighted scoring, task and artifact triggers, phases, flags | Rank more than 3 skills; route from text | Only needed once the library exceeds 3 skills. **D-M10:** sort by maximum matched weight, then risk, then sum; use Kahn's algorithm for the topological sort. **D-M3:** phase `unknown` must be handled. |
| Manual protocol | Routing without Python | **Zoom-out nit / D-M10:** a hand-scored result is not deterministic, so it may never count toward evals or autopilot. |
