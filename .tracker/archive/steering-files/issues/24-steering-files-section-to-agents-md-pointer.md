# 24: The Steering files section moves to the `AGENTS.md` pointer

Status: resolved
Blocked by: 23

Spec: [../spec.md](../spec.md), After the line-by-line review (stories 97 and 98). Source: [../review-checklist.md](../review-checklist.md), section 11, note 6.

## What to build

`CODING_STANDARDS.md` loses its Steering files section: it is a routing line, not a coding standard. Bake's pointer in `AGENTS.md` is widened so that it covers a review: "Read `docs/agents/steering.md` before editing a Steering file or reviewing a diff to one." `CODING_STANDARDS.md` then ends after Prose.

## Acceptance criteria

- [x] Checked first and noted in Comments: whether a review subagent (the Standards subagent of `/code-review`) gets `AGENTS.md` in its context on its own. If it does not, the line goes under "Read first" in `CONTRIBUTING.md` and the pointer in `AGENTS.md` stays as it is.
- [x] Main seam: the synced `CODING_STANDARDS.md` ends after Prose, and the synced `AGENTS.md` (or `CONTRIBUTING.md`, by the check above) holds the widened line.
- [x] The Factory design doc follows: the part table under `CODING_STANDARDS.md` and the "Bake's pointers" bullet under `AGENTS.md`. The doc-versus-code test passes.
- [x] `AGENTS.md` stays under its budget.
- [x] bakefile is resynced, and `bake lint` passes.

## Comments

- **The investigation**: the Standards subagent of `/code-review` does not get `AGENTS.md` in its context on its own. Its skill (`~/.claude/skills/code-review/SKILL.md`) has the parent agent assemble the list of standards-source files and paste it into the sub-agent's prompt with the smell baseline; the only files it must be on the list are `CODING_STANDARDS.md` and `CONTRIBUTING.md`, and it never names `AGENTS.md`. It tells the parent the sub-agent "has no other access" to what is pasted, so the sub-agent works from the list it is given. Nothing outside the worktree was modified. Per the Implementation Decision, the widened line went under "Read first" in `CONTRIBUTING.md` and the pointer in `AGENTS.md` stays as it is. Should the skill ever paste `AGENTS.md`, story 97's wording moves back with one template edit.
- **Main seam**: the Steering files section leaves `managed/coding-standards.md`, so the synced `CODING_STANDARDS.md` ends after Prose. The widened line, worded as story 97 has it ("before editing a Steering file or reviewing a diff to one"), sits in the Read first part of `managed/contributing.md` after the `CODING_STANDARDS.md` line, which keeps the list sorted by path.
- **Synced here**: `CODING_STANDARDS.md` is 5,360 characters against the 12,000 budget; `AGENTS.md` is untouched at 2,652 against the 6,000 budget. A second `bake mc sync` reports the managed content up to date.
- **Design doc**: the "Steering files: one line for reviews" row leaves the `CODING_STANDARDS.md` parts table; the "Why managed" bullet loses the clause the section served (the review of a Steering-file diff is now routed by `CONTRIBUTING.md`); the `CONTRIBUTING.md` Read first row names `docs/agents/steering.md`. The "Bake's pointers" bullet under `AGENTS.md` stays as the criterion says. The docs site "What you get" row for `CODING_STANDARDS.md` drops **Steering files**. `tests/unit/bakelib/factories/test_design_doc.py` passes.
- **Tests**: `TestCodingStandards` ends the fixed text after Prose; the drift test edits a fixed section that survives (the Comments review line) and is renamed accordingly; the upgrade fixture keeps the old one-block template, Steering tail included, and still upgrades to the new layout. `TestContributing` expects the new Read first line. The template suite expected files are regenerated for `coding-standards.md` and the three `contributing.md` variants.
- **Checks**: `bake lint` and `bake lint --all-tiers` pass (17 steps); `bake test` passes (5,156 tests, 1 skipped, 3 xfailed), the doc-versus-code test included.
