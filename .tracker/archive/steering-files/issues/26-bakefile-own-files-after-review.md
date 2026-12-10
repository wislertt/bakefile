# 26: bakefile's own files after the review

Status: resolved
Blocked by: 24

Spec: [../spec.md](../spec.md), After the line-by-line review (stories 99 to 101). Source: [../review-checklist.md](../review-checklist.md), section 11, note 3 and the block table of note 4.

## What to build

Hand edits to this repo's own Editable blocks, with no change to a template or to bakelib.

- **`AGENTS.md`:** the eight pointers of the repo's block are sorted by path, in the order note 3 gives.
- **`CODING_STANDARDS.md`:** the repo's block is cut as the table of note 4 says. What stays is the seam rule in its first two sentences plus "new and changed Spaces are reviewed against this rule", and the NumPy docstring line, which is an open decision for the maintainer.
- **Tests README:** it takes the `mock_ctx` rule, without the code example, and its line that cites `CODING_STANDARDS.md` for that rule is reworded.

## Acceptance criteria

- [x] The eight pointers are in path order, and no pointer is added, dropped or reworded.
- [x] The repo's block of `CODING_STANDARDS.md` holds only the seam rule (two sentences and the review line) and the NumPy docstring line. The line on which tools the lint command runs, Naming, Types, Environment variables, Testing, Lint checks and House rules are gone.
- [x] The tests README states the `mock_ctx` rule once, and nothing in the repo still cites `CODING_STANDARDS.md` for a rule that was removed.
- [x] Principle 4 of the Factory design doc still reads right where it names the seam rule in `CODING_STANDARDS.md`.
- [x] The size of `CODING_STANDARDS.md` before and after is in Comments.
- [x] `bake mc sync` reports the repo up to date, and `bake lint --all-tiers` passes.

## Comments

2026-12-09:

- **Pointer sort**: the eight pointers of the `body` block are in the order note 3 gives (`docs/reference/architecture.md`, `docs/reference/ci-caching.md`, `docs/site/bakelib/managed-content.mdx`, `src/bake/bakebook/README.md`, `src/bake/ui/README.md`, `src/bake/ui/logger/README.md`, `src/bakelib/factories/README.md`, `tests/README.md`). The diff moves two lines and rewords none; none is added or dropped. `AGENTS.md` stays at 2,652 characters against the 6,000 budget.
- **`CODING_STANDARDS.md`**: the repo block holds the seam rule in its first two sentences and the review line, and the NumPy docstring line (left in per story 100 until the maintainer decides), each under the heading it had; nothing bans a `##` heading in this block, so the cut kept them. Gone: the tools line, Naming, Types, Environment variables, Testing with its code example, Lint checks, House rules, and the seam rule's table and two bullets. The file is 5,360 characters before the cut and 1,001 after, against the 12,000 budget.
- **Tests README**: the `mock_ctx` rule, without the code example, sits in "Stepped commands", where its one exception (the `PostUpdateProcess.run` patch for the `bake update` tests) already lived, so the rule and its exception read together; the line no longer names `CODING_STANDARDS.md`. A repo-wide search finds no other citation of that file for a removed rule: what remains is bake's two fixed pointers and the files that describe the surviving parts. Nothing was stopped: every edited line sits in an editable block (`AGENTS.md` `body`, `CODING_STANDARDS.md` `body`) or in `tests/README.md`, which is no one's managed file.
- **Principle 4**: `src/bakelib/factories/README.md` still reads right where it names "the seam rule in `CODING_STANDARDS.md`": the rule it names is the two sentences that survive. The design doc needed no change.
- **Checks**: `bake mc sync` relocked the two edited blocks and reports the managed content up to date; a second sync changes nothing. `bake lint --all-tiers` passes (17 steps); `bake test` passes (5,156 tests, 1 skipped, 3 xfailed).
