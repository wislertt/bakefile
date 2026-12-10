# 25: Lint step: a comment is one line

Status: resolved
Blocked by: None (can start immediately)

Spec: [../spec.md](../spec.md), After the line-by-line review (stories 95, 96 and 103). Source: [../review-checklist.md](../review-checklist.md), section 11, note 5 (the lint part).

## What to build

A named lint step of the Python Space fails on a comment longer than one line: two `#` comment lines in a row in a Python file. Its message names the file and the line and states the rule (one line, only for a non-obvious why). It is the part of the comment rules that fails a run. The Factory ships no such step, because it does not know the stack.

Count before fixing: the first thing to do is run the check on this repo and write the count, by kind, in Comments. If bringing this repo in line means more than about 100 comments to change, stop after the count and the step's code, leave the step out of this repo's default lint, and report to the maintainer.

## Acceptance criteria

- [x] The count on this repo, by kind (licence headers, pragma lines, commented-out code, prose of two or more lines), is in Comments, with the exceptions the step makes and the reason for each.
- [x] A Python file with a comment of two lines fails the step with a message that names the file, the line and the rule. A file with only one-line comments passes. Two one-line comments separated by code pass.
- [x] The step is a named step in the fast tier, so a bakebook class can replace or remove it, and a test shows a bakebook that removes it passing. Prior art: the tests of the commented-out-code rule.
- [ ] This repo's Python code passes the step: each longer comment is cut to one line or removed, and where it explained a surprise in the repo's own code, the code is renamed or restructured only if that is a small change. No behaviour changes.
- [x] The docs site page of the Python Space names the step and how to remove it.
- [x] `bake lint --all-tiers` and `bake test` pass.

## Comments

- **2026-12-09, count before fixing**: a throwaway tokenize counter over the repo's tracked `.py` files finds 238 runs of two or more full-line `#` comment lines in a row. By kind: prose of two or more lines 237; pragma lines 1 (the PEP 723 inline script metadata block of `examples/simple/bakefile.py`); licence headers 0; commented-out code 0 (five runs look code-shaped to a crude heuristic but are prose; the commented-out-code rule of ticket 08 already fails real ones). 238 is over the about 100 the ticket sets, so per the ticket this run stops after the count and the step's code and tests: no comment of the repo is changed, and the step stays out of the repo's default lint (`MyBakebook._get_lint_steps()` removes it by name, guarded so `bake lint` also works on a released bakefile, which ships no such step). Bringing the repo in line, 237 findings by the step, is left to the maintainer.
- **Exceptions the step makes, and the reason for each**:
    - A shebang line (`#!`) is dropped before the runs are computed: an interpreter directive, not a comment. The count found none.
    - A PEP 723 inline script metadata block, from its `# /// <name>` line to its bare `# ///` twin, is exempt: the format is mandated by PEP 723 and cannot be rewritten. The count found one.
    - The file's leading comment run is exempt when a line of it names a licence (`copyright`, `licence`/`license`, `spdx`), and only that run: the count found zero, but the design doc's keep-list keeps licence headers, so the exception is built and tested for the repos that have one. A prose run below the header still fails.
    - No exception for a standalone pragma line (`# type: ignore` on its own line): the count found none, and such a line can sit on the code line it annotates.
- **Dry run**: the step reports nothing in a dry run, as every other check of `bake lint` effectively does (their commands print, nothing executes). It reads the project from the process cwd, walks ruff's default excludes plus build output, filters gitignored paths with `gitignored`, and reports through `report_problems`, per `CODING_STANDARDS.md`.
- **Message shape**: `module.py:2: a comment of 2 lines; a comment is one line, and only for a non-obvious why`, one line per run, after the steering check's `{path}: {problem}; {rule}` shape.
- **What changed**: the named step `one-line-comments` in the Python Space (fast tier, `check` checkpoint, parallel, `src/bakelib/spaces/python/space.py`) and its analysis (`src/bakelib/spaces/python/comments.py`); tests in `tests/integration/fixtures/bakelib/test_python_lint_rules.py` (failure message, two pass cases, both exceptions) and `tests/unit/bakelib/spaces/python/test_python_space.py` (the step in the run, a bakebook that removes it passing); audit row in `tests/unit/bakelib/spaces/base/test_lint_checkpoints.py`; `docs/site/bakelib/spaces.mdx` names the step, its exemptions, its dry-run behaviour and its removal, in the prose and both lint-step tables; `bakefile.py` removes the step for this repo with the count as the reason.
- **Checks**: `bake lint --all-tiers` 17 passed; `bake test` 5,144 passed, 1 skipped, 3 xfailed; the new fixture tests 8 passed.
- **2026-12-09, review-fix**: the unticked criterion, this repo's Python code passing the step, is open by design, maintained by the count rule: 238 findings are over the about 100 the ticket sets, so the step stays out of the repo's default lint and the findings stay with the maintainer.
