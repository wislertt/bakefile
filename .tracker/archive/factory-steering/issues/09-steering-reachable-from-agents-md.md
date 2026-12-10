# 09: Every Steering file reachable from `AGENTS.md`

Status: resolved
Blocked by: 06

Spec: [../spec.md](../spec.md), "Checks" and "`AGENTS.md` and `CODING_STANDARDS.md`". Decided 2026-12-07 during implementation: Steering files must be reachable without any skill, because an agent without Matt's skills only has `AGENTS.md` loaded.

## What to build

- The managed "Steering files" section of the `AGENTS.md` template gains a pointer to `CODING_STANDARDS.md` for writing code and reviewing a diff, so a fresh Factory repo reaches it without `/code-review`. Wording kept to the minimum: it is pushed into every context.
- Ticket 06's steering check gains the reverse of its map-coverage rule: every `pointed` row of the Steering map must be reachable from `AGENTS.md` through at most two pointers (`AGENTS.md` names it, or names a file that names it). `pushed`, `skill` and `check` rows are exempt. A failure names the file and the fix: add a pointer in `AGENTS.md` or in a file it points to, or drop the row if nothing needs the file.

## Acceptance criteria

- [x] Main seam: a fresh Factory repo's `AGENTS.md` names `CODING_STANDARDS.md`; template suite snapshots updated.
- [x] Main seam: a repo row with no pointer chain fails with the named fix; a row reached in one hop and one reached in two hops pass; exempt rows pass.
- [x] bakefile: `bake mc sync` applied, `bake lint` passes. If bakefile's own body now repeats the managed `CODING_STANDARDS.md` pointer, the duplicate is listed in Comments for the maintainer, not removed.
- [x] Perf: the steering check stays within ticket 06's budget. Numbers in Comments.
- [x] Factories docs page mentions the rule.
- [x] Retro notes file written.

## Comments

- Implemented on `worktree-agent-aa0f43ac33ef3f90c`. The managed Steering files paragraph of `AGENTS.md` now opens with "Read `CODING_STANDARDS.md` before writing code or reviewing a diff." (`src/bakelib/factories/managed/agents.md`); the three `agents.md` snapshots were regenerated.
- New rule in `src/bakelib/factories/steering_check.py` (`_unreachable_problems`): every `pointed` path must be named in `AGENTS.md` or in a `.md`/`.mdx` file `AGENTS.md` names. Both hops read the whole file, bake text included, so the managed pointers count. A folder row is reached by any path inside it. Failure: "docs/agents/steering.md: `<path>` is not reachable from AGENTS.md; add a pointer in AGENTS.md or in a file it points to, or drop the row if nothing needs the file".
- Deviation 1: `docs/agents/steering.md` is not a hop, since its map names every row and would make every row reachable.
- Deviation 2: bake's default example row (`README.md`, pointed) in the `repo` block is checked only once the repo edits that block, as with the dead-path rule. Otherwise every fresh Factory repo fails `bake lint`, since its `AGENTS.md` stub names no `README.md`. Bake rows are always checked, so a fresh repo's lint passing proves they are all reachable (`docs/adr/` in two hops through `docs/agents/domain.md`).
- Tests (`tests/unit/bakelib/factories/test_factory.py`): `test_agents_md_points_to_coding_standards_md`; in `TestLintSteering`, an unreached row fails naming the fix, a third hop fails while hops one and two pass, one and two hops pass, `pushed`/`skill`/`check` rows pass unreached. `uv run pytest tests/unit/bakelib/factories tests/unit/bakelib/managed_content tests/unit/bakelib/test_init.py tests/unit/bakelib/spaces/base`: 1498 passed.
- Live: `bake mc sync` rewrote `AGENTS.md` and `bake.lock`; `bake lint` gives "✓ steering", "✓ lint 14 passed, 3 not run". Every bakefile repo row is reached in one hop; `.claude/skills/software-factory/` is a `skill` row and exempt.
- Duplicate for the maintainer (left in place): bakefile's `AGENTS.md` body line "- Before adding or editing code: `CODING_STANDARDS.md` (coding standards, including test conventions)." now repeats the managed pointer.
- Perf (load average about 7 to 10): `BaseFactory._check_steering()` in-process on bakefile, 50 runs each, alternating: with the new rule mean 38.1 and 37.4 ms (min 31.3, 32.5), with it patched out mean 34.8 ms (min 31.1). The rule costs about 1 to 3 ms, within noise, so the check stays well inside ticket 06's 0.2 s budget. `bake lint` wall time 1.9 s.
- Retro notes: `.tracker/active/factory-steering/retro/2026-12-07-09-implement.md`.
