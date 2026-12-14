# `test` becomes a stepped command

Status: ready-for-agent

Grilled on 2026-12-13 from the backlog item split out of the build-deploy spec. The PoC in `poc/` shows the CLI shape and the multi-tier case.

## Problem Statement

`test` is a plain `@command` on the base Space, with `test-integration` and `test-all` beside it, each Space overriding them by hand. A project whose tests span several stacks has no way for each stack Space to add its own part. zerv's `test` is rust, then python (after `maturin develop`), then js (after `cargo build`), written as a hand-made mixin. A project that must build before testing (resume-as-code, portfolio) calls `self.build()` from inside `test`. There is no plan, no tally and no per-suite selection shared across Spaces.

Making `test` stepped the way `lint` is would fold a passing step to one line. For lint that is right; for tests it is wrong: on a pass the developer still wants to see that the tests ran, the pass count, the coverage table and the slowest tests.

## Solution

`test` becomes a stepped command with three tiers, `unit` (the default), `integration` and `e2e`, built from steps each Space adds through one builder. `bake test` runs unit, `bake test -s` adds integration, `bake test -a` runs everything and `bake test --tier integration` runs one suite.

A step can belong to several tiers and runs when any of them is selected, so a build step the tests need is tagged with every tier that needs it and runs whichever suite is picked.

A step can say it does not fold. Test steps keep pytest's default output on a pass (dots, pass count, coverage table, `--durations`); a build step in the same run still folds to one line.

`bake test-integration`, `bake test-e2e` and `bake test-all` stay, as hand-written shortcuts over `test` that take `--plan` and `test`'s own options. Everything else goes through `bake test`.

## User Stories

1. As a developer, I want `bake test` to run my unit tests by default, so that the common case stays one short command.
2. As a developer, I want a passing test run to show pytest's default output (dots, pass count, coverage table), so that I can see the tests actually ran.
3. As a developer, I want `bake test --durations 10` to show the ten slowest tests, so that I can find slow tests by name.
4. As a developer, I want a build step in a test run to fold to one line on a pass, so that a long compile log does not bury the test output.
5. As a developer, I want a failing build step to keep its full output, so that I can see why the tests never started.
6. As a developer, I want a failing test step to keep its full output, so that I can see which tests failed.
7. As a developer, I want `bake test -s` to run unit and integration tests, so that one command covers what I run before a pull request.
8. As a developer, I want `bake test -a` to run every suite, so that I can run everything locally the way CI does.
9. As a developer, I want `bake test --tier integration` to run only the integration suite, so that I can rerun one suite without the others.
10. As a developer, I want `bake test --tier integration` to still run the build step the integration tests need, so that a single-suite run does not fail on a missing build.
11. As a developer, I want `bake test --plan` to list every test step with its tiers and whether it is selected, so that I know what a run will do before it runs.
12. As a developer, I want `--plan` to show a step's tiers as a list such as `unit, integration, e2e`, so that I can see why a build step is selected.
13. As a developer, I want `bake test --include` and `--exclude` to work as they do for lint, so that I can skip a step such as an already-done build.
14. As a developer, I want `bake test-integration` to keep working, so that my habit and CI scripts do not change.
15. As a developer, I want `bake test-e2e` and `bake test-all` to work as shortcuts too, so that every suite has a short name.
16. As a developer, I want `bake test-integration --plan` to show what the shortcut would run, so that I can check it without running it.
17. As a developer, I want `bake test-integration --durations 10` to work, so that the shortcut keeps the option it has today.
18. As a developer, I want `bake test-integration --help` to tell me to use `bake test` for other flags, so that I know where `--include` and the rest went.
19. As a developer in a project with no `tests/integration/` folder, I want `bake test --tier integration` to say there is nothing to run and exit 0, so that a missing suite is not a failure.
20. As a developer in a project with no tests at all, I want `bake test` to say there is nothing to run and exit 0, so that it no longer fails with "not available".
21. As a Space author, I want to add test steps through one builder, as I add lint steps, so that every stack Space contributes to the same command.
22. As a Space author, I want to tag a step with several tiers, so that a prepare step serves exactly the suites that need it.
23. As a Space author, I want a misspelt tier inside a list of tiers to fail with the same "No tier named ..." error and hint, so that a typo is caught where the step is written.
24. As a Space author, I want to mark a step as not folding, so that its output stays on a pass while other steps fold.
25. As a Space author, I want a not-folding step to stay allowed in parallel with others where it is safe, unlike an interactive step, so that the field means only "keep output".
26. As a project author, I want to replace or remove a test step by name in my bakefile, so that I can change how my suites run without overriding the command.
27. As a project author, I want PythonSpace to add a pytest step only for each of `tests/unit/`, `tests/integration/` and `tests/e2e/` that exists, so that my plan lists only suites I have.
28. As a project author with a stack Space such as NodeSpace, I want its existing test to become a step of `test`, so that `bake test` keeps running it.
29. As a bakebook author outside bakelib, I want a step with several tiers to work in my own stepped command, so that the feature is not limited to test.
30. As a maintainer of this repo, I want `bake test`, `bake test-integration` and `bake test-e2e` in CI to keep their names and meaning, so that `test.yml` does not change.
31. As a maintainer of a project on the generated `test.yml`, I want `bake test` there to keep running the unit suite, so that the managed workflow does not change.
32. As a developer, I want `-v` after `test` to unfold every step, as it does for lint, so that I can see the build log when I need it.

## Implementation Decisions

- **A step's tier is one name or several.** `Step(tier=...)` takes a string or a tuple of strings. Every name is checked against the command's tiers with the existing error and hint. A step is kept when any of its tiers is selected; `--include` and `--exclude` work as before. `--plan`'s TIER column joins several tiers with `, `. A join keeps a member step's tiers as they are. The Tier glossary entry already says this.
- **A new step field, `fold`, default `True`.** A step with `fold=False` keeps its output on a pass, as an interactive step does today, but carries no other meaning: it may be parallel. `-v` still unfolds every step. The PoC used `interactive=True` as a stand-in.
- **The base Space gets a stepped `test`** built by `_get_test_steps(**options)`, the way `lint` is built by `_get_lint_steps`. The collection has phases `prepare` then `test`, and tiers `unit`, `integration`, `e2e` with default `unit`. The base collection holds no steps.
- **`test` takes `--durations` (`-d`) as its own option** and passes it to the builder as an option, as lint's options reach `_get_lint_steps`. A step whose runner has no such option ignores it.
- **No step selected means nothing to run, exit 0.** This replaces "not available" for `test`. The exact message is the implementer's choice, in the style of the existing stepped messages.
- **Shortcuts are hand-written plain commands** on the base Space: `test-integration` runs `test` with `--tier integration`, `test-e2e` with `--tier e2e`, `test-all` with every tier. Each takes `--plan` and `--durations` and nothing else, and forwards them. Its help names the `bake test` flags to use for anything more. Its tally line says `test`. No new `stepped_command` argument and no generated commands.
- **PythonSpace's test steps** run pytest with the options the current `_test` helper builds (coverage, markers, xdist when installed, `--durations`), with `fold=False`. It adds a step per test folder that exists: unit (`tests/unit/`, or `tests/` when there is no `tests/unit/`), integration and e2e. Step names follow the existing step naming rules for a tool's name.
- **The pytest-only `-v/--verbose` option goes** from `test-integration`: `-v` belongs to the stepped flags, and pytest runs with its default output.
- **NodeSpace's `test`** (the package.json test script) becomes a unit step with `fold=False`, keeping today's behaviour.
- **This repo's bakefile** moves its `test`, `test-integration` and `test-e2e` overrides into `_get_test_steps` (xdist on, no coverage for e2e as today), and its shortcuts keep their names, so `test.yml` does not change.
- **No `bdt` join.** `bd` stays `build` then `deploy`.

The shortcut shape, trimmed from the PoC:

```python
@command(
    name="test-integration",
    help="Run integration tests (= bake test --tier integration; use bake test for other flags)",
)
def test_integration(
    self, plan: params.PlanOption = False, durations: DurationsOption = None
) -> None:
    self.test(tier=["integration"], plan=plan, durations=durations)
```

## Testing Decisions

- One seam: run the command through the CLI with `invoke(...)` from the shared stepped test helpers, and assert what a user sees: the `--plan` table, the rows and the tally, whether a step's output stayed or folded, the exit code, and which commands ran (`ctx.run` mocked). No test reaches into the planner or `Steps` internals.
- **bake level** (prior art: the own-stepped-command tests under `tests/unit/bake/steps/`, and the added-tiers tests): a test bakebook's own stepped command shows that `--tier X` keeps a step tagged with several tiers that include X and drops one that does not; `-s`, `-a` and `--include` behave the same with several tiers; `--plan` shows the joined tier list; a misspelt tier inside a tuple fails with the hint; a join keeps several tiers; a `fold=False` step keeps its output on a pass while its neighbour folds, and may be parallel.
- **bakelib level** (prior art: the lint and setup-dev stepped tests under `tests/unit/bakelib/spaces/base/`, and the Python Space tests): a Space on `tmp_path` with some of the test folders present shows which pytest commands run for `test`, `-s`, `-a`, `--tier integration`, `test-integration`, `test-e2e`, `test-all` and `--durations 5`; a missing folder adds no step; no selected step exits 0 with the message; `test-integration --plan` prints the plan; `test-integration --help` lists only `--plan` and `--durations`; NodeSpace's test script runs as a unit step.
- A good test checks behaviour a user can see on the command line, not how the planner stores tiers.

## Out of Scope

- Moving zerv, portfolio and resume-as-code onto the stepped `test` (separate repos). This spec gives them the pieces: several tiers per step for zerv's builds, a `prepare` phase for portfolio's and resume-as-code's build.
- A RustSpace test step (`cargo test`). RustSpace has no `test` today; adding one belongs with zerv's move.
- Per-test names on a pass (pytest `-v`). It can come back later as a test option under a new name.
- A `bdt` join, or any join with `test`.
- A shortcut feature in `stepped_command` (a preset tier, its own name in the tally).
- "A step runs when a step that needs it runs": more precise than several tiers, but a larger runner change with no case yet.

## Further Notes

- Not settled in the grilling, for the implementer to raise before deciding: `test`'s `fail_fast` default. Lint keeps going so one run shows everything; a test run whose `prepare` step failed should not run its test steps.
- Glossary: Tier updated for several tiers per step; Fold added.
- The PoC is in `poc/` with a README listing the commands to try.
