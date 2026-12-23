# 01: `DesignPrinciplesFactory`, used in bakefile

**What to build:** a repo that lists `DesignPrinciplesFactory` gets a managed `docs/reference/design-principles.md`, the pointers that lead agents to it, and a lint step. bakefile lists it and seeds its own doc. Build it as `../spec.md` says, proposals and "Taken as recommended" included.

**Blocked by:** None (can start immediately).

Status: resolved

## Files

- New: `src/bakelib/factories/design_principles.py`, `src/bakelib/factories/managed/design-principles.md` and `src/bakelib/factories/_docs/design-principles-factory.md`. Write the last one first.
- `src/bakelib/factories/core.py`: the rename to `_get_steering_rows()`, and the seams `_get_content_homes()` and `_get_retro_prune_steps()`. The rename also reaches `src/bakelib/factories/tracker/local_markdown.py`.
- `src/bakelib/factories/managed/steering.md`: the hooks `homes` and `retro_prune`.
- `src/bakelib/factories/steering_check.py`: reuse `_doc_pointers`.
- Exports in `bakelib.factories` and `bakelib`.
- `bakefile.py`, and what it changes here: the new doc, `AGENTS.md`, `docs/agents/steering.md`, `CODING_STANDARDS.md` and `bake.lock`.
- Docs: `src/bakelib/factories/README.md`, `_docs/base-factory.md`, `_docs/retro.md`, `docs/site/bakelib/factories.mdx`, the list of Spaces and the lint steps in `docs/site/bakelib/spaces.mdx`, and `.agents/skills/verify-bakefile/features/lint.md`.

## Acceptance criteria

- [x] The class is an optional add-on: it sets no `factory_slot`, and `REQUIRED_SLOTS` and the slot check do not change.
- [x] With the class, in any base order, sync writes the doc, the `AGENTS.md` pointer, the Steering map row, the content-home row and the retro step.
- [x] Without it, a Factory repo's rendered files are the same as before the change.
- [x] bake owns the header and layout; the rules are in the editable `rules` block, which a second sync keeps. Taking over a hand-written doc keeps its text there.
- [x] The `design-principles` lint step fails, naming the file and the fix, on a tracked README with `## Principles` and no `AGENTS.md` pointer, and on a doc over `principles_char_limit` (6,000 by default).
- [ ] No use of `_get_tracker_steering_rows` is left in `src/`, `tests/` or `docs/`, except the check that refuses a class defining it and that check's test, and the PR body names the breaking rename.
- [x] bakefile's doc holds the four seeded rules and "Wrapped tools". `CODING_STANDARDS.md` keeps one review line naming Library scope (changes under `src/`) and Wrapped tools (every change) in the new doc, and Factory principle 4 cites the new path.
- [ ] `bake lint --all-tiers` and `bake test` pass on bakefile itself.

## Tests

- `tests/unit/bakelib/factories/test_design_principles.py` (new): sync with and without the class, takeover and lint step, by "Testing Decisions" in the spec.
- `tests/unit/bakelib/factories/test_design_doc.py`: reads the new `_docs/` file and composes the class into `FactoryBakebook`.
- Template: the expected files, through `test_templates.py`.

## Overlaps

Merges second.

- `local-files-in-worktree`: `bake.lock` only. After merging it in, run `bake update-expected` instead of merging the lock by hand.
- `release-age-delay`: each adds a lint step, so both edit the lint steps in `spaces.mdx` and `features/lint.md`.
- `.tracker/backlog/arbitre-skipped-lookups-pass.md`, built now in its own worktree: the lint steps in `spaces.mdx`.

## Comments

2026-12-23, implement: the rename, the class with its doc and seams, and the lint step are built and tested. Left: list the class in `bakefile.py`, seed the rules, sync, add the Steering map row of `_docs/design-principles-factory.md`, and run the full checks.

2026-12-23, implement: bakefile lists the class, and its doc holds the four rules and "Wrapped tools". Two boxes stay open for steps after this run. No use of `_get_tracker_steering_rows` is left, but the PR body that names the rename is not written yet. `bake lint --all-tiers` passes, but the full `bake test` still has to run on the finished branch.

2026-12-23, review-fix: a class that still defines `_get_tracker_steering_rows()` now fails with an error naming `_get_steering_rows()`, and the review line checks Wrapped tools on every change again. The two open boxes stay open.
