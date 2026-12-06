# TECHNĒ Skill Library + State-Driven Router: Build Prompt

> Paste everything below the line into the agent. Fill in the three `<<...>>` placeholders first.
> Run this prompt in a strong planning model. Run implementation phases in your usual coding model.

---

## Role and goal

You are building the next version of my agent skill library. It has two parts:

1. **TECHNĒ**: a library of procedural engineering skills derived from *Designing Data-Intensive Applications*, 2nd ed. (Kleppmann and Riccomini). The skills are written for coding agents doing the work, not as study notes.
2. **A deterministic routing layer**: one command looks at the current state of the build, picks the next unit of work, and attaches the best one to three skills for that unit. It then keeps going without asking me, within a fixed authority envelope, until it hits a stop condition.

Both parts must work in any harness: Claude Code, OpenAI Codex, GitHub Copilot, and any agent that can read a folder of Markdown files and run a script.

The aim is better agentic coding, measured against a no-skill baseline. Adding more skills is not the aim.

## Inputs (read all of these before designing anything)

| Input | Path | What it is |
|---|---|---|
| NEXT v1.2.x | `<<path>>/next/` | My existing next-task selector and executor. It already has an authority matrix (Green/Yellow/Red), a one-unit stop, and skill-routing rules. |
| 3D CHESS v0.2.0-candidate | `<<path>>/3d-chess/` | My read-only strategic lookahead. It recommends sequences and never executes. It has a board-check contract and `NO_STRATEGIC_CHANGE` / `NEEDS_EVIDENCE` outputs. |
| CHESS/NEXT research | `<<path>>/Research/` | The design rationale behind both. |
| TS→Rust Opportunity Audit | `<<path>>/SKILL TS2RUST RESEARCH/` | A skill spec plus draft package. Treat it as a peer skill to harden with the same standard. |
| TECHNĒ concept review | `<<path>>/techne-engineering-skills-concept-review.md` | An independent review of the DDIA library idea. **Its corrections are binding** (listed under Constraints). |
| Existing DB workflow catalog | `<<path or "NOT_FOUND">>` | Schema migration audit, index/bloat, plans, locks, pooling, backfills, isolation, backup/restore drills. |
| Governance | `<<AgentOps GLOBAL_POLICY / AGENTS.md / CLAUDE.md paths>>` | These take precedence over everything here. |

If an input is missing, say so and continue with what exists. Do not invent its contents.

## Constraints (non-negotiable)

**From the TECHNĒ review:**
- Organize skills by **trigger and job** ("migration proposed", "p99 latency regressed", "retry added to a write path"), not by book chapter. Chapter mapping lives only in `sources/ddia-2e.reference.md` and in each skill's `metadata`.
- Each `SKILL.md` stays under 500 lines and roughly 5k tokens. It is procedure first: steps, evidence to collect, decision rules, stop rules. Depth goes in `references/`. No chapter summaries.
- Never attach more than 3 skills to one unit of work. Four or more lowered results in SkillsBench.
- Agents must not write or ratify their own skills. Proposed skill edits are drafts for human review.
- Wave one refactors the existing DB catalog and adds DDIA grounding. Do not duplicate procedures that already exist in NEXT, 3D CHESS, PRIME, or that catalog.
- Resolve the overlaps the review lists: DS-002/011, DS-001/003, DS-006/007, DS-008/012. Fold durable execution into DS-008/DS-012. Add backup/restore verification as a P0 candidate.
- Every tool-specific claim cites a primary current source (Postgres docs, Neon docs, IETF draft, and so on). DDIA supplies principles only.
- Do not copy book text. Write procedures in your own words and cite the chapter and section.

**Portability:**
- Follow the Agent Skills spec. `name` is lowercase ASCII with hyphens and matches its directory (`techne-safe-migration`, not `TECHNĒ/DS-005`). IDs, versions, DDIA mapping, and routing triggers go in the `metadata` map.
- Keep one canonical source tree. Generate projections into `.claude/skills/`, `.agents/skills/` and `.github/skills/`, using flat directories. Test whether symlinks work in each harness before relying on them. Nested family folders are unverified, so do not use them.
- The router is a plain script (Python stdlib or a single portable binary) plus a plain-text protocol. It needs no harness-specific APIs and no network access. A harness that cannot run the script can follow the same protocol by hand from `ROUTER.md`.
- `skills-ref validate` (or an equivalent linter) runs in CI as a required gate, because harnesses fail silently on bad frontmatter.

**Router and NEXT relationship:**
- Do not build a second registry, tracker or task selector. The router is a **deterministic pre-pass that NEXT consumes**, or a hardened NEXT routing step. Pick one, justify it, and keep NEXT's invariants.
- NEXT currently forbids automatic next-task loops. My new requirement is an **opt-in bounded autopilot** that must coexist with that rule:
  - It is enabled only by an explicit invocation (for example `NEXT AUTO <budget>`), never by default.
  - It runs only **Green** actions from NEXT's authority matrix. Any Yellow or Red action stops the loop and reports.
  - It needs a hard budget (units, wall time, or tokens; whichever comes first) and stops on any failed validation, unresolved ambiguity, `NEEDS_EVIDENCE`, ownership conflict, or hold.
  - It writes one receipt per unit: state observed, candidates considered, skills selected and why, actions taken, validation evidence. Validation is observed results only, never claimed.
  - 3D CHESS stays read-only. The loop calls it only when a board-check trigger fires and treats its output as advice.
- If this cannot be made consistent with GLOBAL_POLICY, stop and tell me which rule blocks it. Do not route around it.

## What to design: the routing algorithm

Routing must be **deterministic first and model judgment second**. The same state should produce the same route.

1. **Observe state into a typed vector.** Use only cheap, verifiable signals:
   - Changed paths and file types, for example `migrations/**`, `*.sql`, ORM schema files, queue or consumer code, retry/timeout code, and new external calls.
   - Diff features such as `ALTER TABLE`, new indexes, transaction blocks, `SELECT ... FOR UPDATE`, idempotency keys, and cache writes.
   - Lifecycle phase: plan, implement, review, release, incident.
   - Test and CI status, open review comments, and active holds.
   - Declared workload facts where they exist: tenancy, data volume, latency SLOs.
2. **Have each skill declare machine-readable triggers in `metadata`.** Each skill lists `activate_when` predicates over that vector, `exclude_when` predicates, `requires` (evidence or tools), `phase`, `risk_tier`, and `conflicts_with`.
3. **Match, score and cap.** Compute a score from explicit features: predicate hits, phase fit, risk tier, and specificity. Penalize overlap with already-selected skills. Break ties by a documented fixed order. Return 0 to 3 skills. Zero is a valid answer.
4. **Escalate to model judgment only when the rules don't decide.** That means equal scores across different skill sets, or no predicate hits on a clearly non-trivial change. Use NEXT's Jev evaluator path only where policy allows it. Log every escalation.
5. **Emit a routing receipt.** It holds the input vector hash, the matched predicates, the scores, the chosen skills, the rejected candidates and why, and the router version. The receipt makes routing replayable and testable.
6. **Use proactive triggers, not just requested ones.** A migration file in the diff routes to safe-migration even if nobody asked. A new retry on a write path routes to idempotency. A failing p99 benchmark routes to query or performance analysis. This is the core behavior I want.

## Deliverables, in phases (stop and report at each gate)

**Phase 1: Inventory and gap audit (read-only).**
- Build a capability inventory of NEXT, 3D CHESS, the TS→Rust audit, the DB catalog, and any installed skills you can verify. For each one, record its purpose, triggers, overlaps, contract gaps, and missing tests.
- Map DDIA concepts to agent situations as a trigger-to-concept-to-skill table. Mark each row as covered, partially covered, or gap.
- Produce the hardening findings for my existing skills: ambiguous activation text, missing exclusion conditions, untestable acceptance checks, and harness-specific assumptions.
- **Gate:** show me the inventory and the proposed wave-one list, at most 12 skills, deduplicated. Wait for my approval.

**Phase 2: Router spec and pilot skill design.**
- Write `ROUTER.md` covering the state vector schema, the trigger predicate grammar, scoring, tie-breaks, the escalation rule, the receipt format, and the autopilot envelope and stop conditions. Include the exact NEXT integration point.
- Write the full design for three pilot skills: safe migration, idempotency and retry safety, and transaction integrity, unless Phase 1 shows a better three.
- **Gate:** show me the spec. Wait for approval.

**Phase 3: Implement the pilot.**
- Implement the router script with unit tests. At minimum, test that fixed state vectors produce fixed routes, the 3-skill cap, exclusion predicates, zero-route cases, and that receipts can be replayed.
- Implement the three pilot skills in canonical form, write the projection generator, and wire up the CI lint gate.
- Put held-out eval cases and graders in a protected location **outside** the skill folders. Only a few public examples go inside each skill.

**Phase 4: Paired evaluation.**
- Run each eval task with and without the routed skills, in at least two harnesses. Report pass-rate lift, routing precision and recall against hand-labeled expected routes, and false activations.
- **Gate:** a skill ships only if it shows lift over the baseline and causes no regressions. Report skills that fail; do not tune them against the held-out set.

**Phase 5: Rollout plan.** List the remaining wave-one skills in priority order. Each one gets triggers, a primary evidence anchor, and an eval plan. Do not build them yet.

## Acceptance criteria

- The same state vector gives the same route every time, as shown by replaying receipts.
- No unit gets more than 3 skills. Zero-route is supported and tested.
- Autopilot never takes a Yellow or Red action, always stops within budget, and writes a receipt per unit.
- Every skill passes the linter and loads in Claude Code and Codex at minimum. Copilot is verified or listed as unverified.
- Pilot skills show measured lift over the no-skill baseline. Results are reported honestly, including any negative ones.
- NEXT's existing acceptance checks and 3D CHESS's acceptance checks still pass.

## Out of scope

- Publishing, installing globally, pushing, opening PRs, or changing hooks and permissions. Those need my separate approval.
- Writing all 12+ skills before the pilot evaluation.
- Any skill whose only content is a summary of book material.
- Embeddings, retrieval, replication and sharding skills, unless a concrete workload in my repos needs them.

## Reporting style

Keep observed facts, inferences, assumptions and unknowns separate. Mark anything you could not verify as `NOT_VERIFIED`. Report what ran, not what should have run.
