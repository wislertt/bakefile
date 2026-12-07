# 03: Tracker lint check

Status: resolved
Blocked by: 02

Spec: [../spec.md](../spec.md), user stories 56 to 58; "Checks".

## What to build

A fast `bake lint` check owned by the local-markdown variant, registered like the `claude-md-link` check. It fails when `.tracker/` has a top-level entry other than `backlog`, `active`, `archive`, `.scratch` (or a gitignored entry); a ticket under `active/` or `archive/` is not named `NN-<slug>.md` or lacks a `Status:` line; or a single file in `archive/` is not named `<YYYY-MM-DD>-<slug>.md`. The content of notes files is ticket 06's. Each failure names the file and the fix. A repo with no `.tracker/` passes.

## Acceptance criteria

- [x] Main seam: one failing case per rule and one passing layout, asserting exit code and the named fix.
- [x] Live: `bake lint` passes on bakefile; a stray top-level folder makes it fail. Output in Comments.
- [x] Perf: `bake lint` wall time against `factory`; this check and ticket 06's together add at most 0.2 s. Numbers in Comments.
- [x] Factories docs page mentions the check.

## Comments

- 2026-12-07: Built.
    - Fast lint step `tracker-layout` (`pre-format`, parallel) registered in `LocalMarkdownTrackerFactory._get_lint_steps()` through `_if_managed`, as `claude-md-link` is. Code in `src/bakelib/factories/tracker/layout.py`; it reports every problem, then exits 2. Rules: a top-level entry other than `backlog`, `active`, `archive`, `.scratch` fails unless `git check-ignore` says it is ignored (git runs only when an unknown entry exists); `{active,archive}/<slug>/issues/*` must match `NN-<slug>.md` (`\d{2,}-<lowercase-slug>.md`) and contain a line starting `Status:`; a single file in `archive/` must match `<YYYY-MM-DD>-<slug>.md`. Dotfiles in `issues/` and `archive/` are skipped. Spec files are not checked.
    - Tests: `TestLintTracker` in `tests/unit/bakelib/factories/test_factory.py`: one failing case per rule with the named fix, a gitignored entry passing (through `.git/info/exclude`, since `.gitignore` is a managed file in the test project), every problem reported, the full layout passing, no `.tracker/` passing. `uv run pytest tests/unit/bakelib/factories tests/unit/bakelib/managed_content tests/unit/bakelib/test_init.py`: 400 passed.
    - Live: `bake lint` on bakefile: `✓ tracker-layout 0.1s`, `13 passed, 3 not run`. With `mkdir .tracker/factory`: `✗ .tracker/factory: not part of the tracker layout; move it into .tracker/backlog/, .tracker/active/ or .tracker/archive/, or gitignore it`, `✗ tracker-layout exit 2`, `12 passed, 1 failed`.
    - Perf: the check takes 2.0 ms in-process on bakefile's `.tracker/` (mean of 100 runs). `bake lint` wall time, 10 alternating runs each, step registered vs not: with, mean 3.38 s (median 3.38 s); without, mean 3.29 s (median 3.15 s). Load average was 22 to 28 from other agents' work, so the spread (1.9 to 6.0 s) swamps the difference; the step runs in parallel with the other `pre-format` checks. Ticket 06 should re-measure both checks together on a quiet machine.
    - Docs: `docs/site/bakelib/factories.mdx` (LocalMarkdownTrackerFactory section) and both lint step tables in `docs/site/bakelib/spaces.mdx`.
    - For ticket 06: Retro notes contents (`archive/<YYYY-MM-DD>-<slug>.md` and `*/retro/*`) are not checked here, and `retro/` folders are not inspected at all.
