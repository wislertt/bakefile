# 11: bakefile cleanup

Status: resolved
Blocked by: 03, 05, 06

Spec: [../spec.md](../spec.md), bakefile adoption and docs (stories 63, 64, 66, 67).

## What to build

This repo's own text is brought in line with the design. `AGENTS.md`: the vocabulary line is removed, topic pointers are reworded as cases, the `bake --help` line is dropped in favour of the managed Commands, and the `bakebook2` procedure moves to the tests README behind one pointer. `CONTRIBUTING.md`: the cache key guide and the release steps move to `docs/reference/` and are linked from "More to read". `CODING_STANDARDS.md`: the "Reference" pointer list is removed and the house rules (the dash rule) are written in the repo's block. `MyBakebook` lists `ZervFlowFactory` in place of `ZervFlowGitHubActionsSpace`.

## Acceptance criteria

- [x] `bake mc sync` is up to date and `bake lint` passes.
- [x] The editable part of `AGENTS.md` is about 1,300 characters (was about 2,100); the PR states both numbers.
- [x] `CONTRIBUTING.md` has the derived Workflow part and holds no maintainer-only procedure.
- [x] Every pointer that named a moved section points to its new home, and the steering check finds no dead path.
- [x] Checked and noted in Comments: whether ruff's docstring convention setting can replace the NumPy line in `CODING_STANDARDS.md`.

## Comments

- Sizes: the editable part of `AGENTS.md` (the `intro` and `body` blocks) went from 2,096 to 1,388 characters, and the whole file from 3,276 to 2,568. The target was about 1,300: the eight pointers now name a case each, which costs more than the topic labels did.
- Where each section went:
    - "Trying a Space for real (`bakebook2` pattern)" from `AGENTS.md`: `tests/README.md`, before "Test Utilities", reached by the `tests/README.md` pointer.
    - "CI caching" from `CONTRIBUTING.md`: `docs/reference/ci-caching.md`, with its headings one level up. `AGENTS.md` points to it and it has a repo row in the Steering map.
    - "Betas and release candidates" (the branches, publishing and the version) from `CONTRIBUTING.md`: `docs/reference/releasing.md`. Its two glossary links follow the move.
    - Both are linked from "More to read" in `CONTRIBUTING.md`.
- Left in `CONTRIBUTING.md` for ticket 12: "Pre-release lower bounds" and "Trying one in a repo", under their old heading. Both address a bake user (the research note sends both to the docs site), so the "no maintainer-only procedure" criterion holds, but the file is not done until ticket 12 moves them.
- `CONTRIBUTING.md`: the hand-written "Workflow" heading is dropped, since bake now writes a Workflow part from `ZervFlowFactory`. Its six bullets stay under "More to read". Two of them repeat bake's "Read first" and are left for the maintainer to cut.
- `AGENTS.md`: the "Read before working" heading is dropped, so the repo's pointers follow bake's under "Read before", as the template's placeholder shows. "Working rules" is unchanged.
- `CODING_STANDARDS.md`: "Reference" is replaced by "House rules" with the dash rule. The block's own opening line ("Coding standards for bakefile, enforced in review") is left, though the design doc says a repo deletes it by hand once: the ticket does not name it.
- Sync order: with the class swap and an edit to the `body` block of `CONTRIBUTING.md` in one go, `bake mc sync` stops with "expected '## Workflow'". Syncing once after the class swap and then editing works.
- No test covers the root `bakefile.py`, so the class swap is verified live, as the spec says: `bake mc sync` is up to date and `bake lint` passes.
- ruff's docstring convention, checked with ruff 0.17.6: it cannot replace the NumPy line.
    - `[tool.ruff.lint.pydocstyle] convention = "numpy"` does nothing until the `D` rules are selected. They would need `D1` ignored, because this repo asks for no docstrings.
    - With that config a Google docstring is reported only where its section name is also a NumPy one (`Returns:` gives `D406` and `D407`). `Args:` and Sphinx `:param:` fields pass, and so does a NumPy docstring that leaves out a parameter.
    - So the setting checks the shape of a NumPy section it recognises, not that a multi-line docstring is in NumPy format. It could back the line up, at the cost of 163 findings in the repo today (82 need a hand fix), most from general `D2` and `D4` rules.
