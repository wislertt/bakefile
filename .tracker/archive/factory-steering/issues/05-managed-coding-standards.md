# 05: Managed `CODING_STANDARDS.md`

Status: resolved
Blocked by: 04

Spec: [../spec.md](../spec.md), user stories 13 to 16 and 61; "`AGENTS.md` and `CODING_STANDARDS.md`".

## What to build

`BaseFactory` manages `CODING_STANDARDS.md` shaped like `AGENTS.md`: the managed header, one editable `body` block (a short stub by default), and a closing managed Steering files section with one line: a diff that changes a Steering file is reviewed against `docs/agents/steering.md`. `mc sync --force` takes an existing file over into `body` (ADR 0024). bakefile's file is taken over with only managed lines added, and its map row in `steering.md` stays correct.

## Acceptance criteria

- [x] Main seam: fresh write with the stub; `--force` takeover keeps existing content in `body`; re-sync is idempotent; lint reports a hand edit to the managed section.
- [x] Template suite: expected file and block snapshot.
- [x] bakefile: takeover diff shows header, block markers and the Steering files section only; `bake lint` passes.
- [x] Retro notes file written.

## Comments

- Implemented on `worktree-agent-a4b0ec1f6312a8894`. `BaseFactory` writes `CODING_STANDARDS.md` from `src/bakelib/factories/managed/coding-standards.md` with `take_over_hand_file(into="body")`: header, editable `body` (stub by default), fixed `## Steering files` section with the one review line. ADR 0024 and `docs/site/bakelib/factories.mdx` name the new file.
- Tests: `TestCodingStandards` in `tests/unit/bakelib/factories/test_factory.py` (fresh stub, `--force` takeover into `body`, idempotent re-sync, lint drift on the managed section); template suite expected file and `body` block snapshot. Factory and template modules: 329 passed; `bake lint` passes.
- bakefile takeover (`bake mc sync` refused, then `bake mc sync --force`): `CODING_STANDARDS.md | 8 ++++` (header, marker and blank lines at the top; blank line, `## Steering files`, blank line and the review line at the end; no rule changed), `bake.lock | 5 +++` (new entry holding the old file as `body`). The `CODING_STANDARDS.md` row in `steering.md` (pointed; Implement, Automated review; Coding standards, Stale steering) stays correct.
- Retro notes: `.tracker/active/factory-steering/retro/2026-12-07-05-implement.md`.
