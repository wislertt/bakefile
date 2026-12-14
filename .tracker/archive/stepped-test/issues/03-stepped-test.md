# 03: `test` becomes a stepped command

Status: resolved

**What to build:** In a Python or Node project, `bake test` runs the unit suite as a stepped command: `-s` adds integration, `-a` runs all, `--tier X` runs one suite, `--plan` lists the steps. A passing pytest step keeps pytest's default output (dots, pass count, coverage table, `--durations`). A project with no tests is told there is nothing to run and gets exit 0. See the spec's Implementation Decisions on the base Space, `--durations`, "nothing to run", PythonSpace and NodeSpace.

**Blocked by:** 02

- [x] The base Space's `test` is a stepped command built by `_get_test_steps(**options)`, with phases `prepare` then `test`, tiers `unit`, `integration`, `e2e` and default `unit`, and no steps of its own
- [x] `test` takes `--durations` (`-d`) and passes it to the builder as an option
- [x] With no step selected, `test` prints a nothing-to-run message in the style of the other stepped messages and exits 0
- [x] PythonSpace adds a pytest step per test folder that exists: unit (`tests/unit/`, or `tests/` when there is none), integration, e2e; each runs pytest with what `_test` builds today (coverage, markers, xdist when installed, `--durations`), with `fold=False`
- [x] NodeSpace's package.json test script is a unit step with `fold=False`; a project without the script gets no step
- [x] PythonSpace's existing plain `test-integration` and `test-all` still work (ticket 04 replaces them)
- [x] Tests at the CLI seam (Space on `tmp_path`, `ctx.run` mocked) show which commands run for `test`, `-s`, `-a`, `--tier integration` and `--durations 5`, that a missing folder adds no step, and the exit-0 message
- [x] The Spaces docs page lists the test steps next to the lint steps

## Comments

- 2026-12-13, maintainer decision on the spec's open question: `test`'s `fail_fast` defaults to on, as for `build`, `deploy` and `bd`, so a test step never runs after its `prepare` step failed. `--no-fail-fast` turns it off. Recorded in `docs/site/concepts/stepped-commands.mdx` (Running one) and `docs/site/bakelib/spaces.mdx` (Test steps).
- 2026-12-13, implementer: the nothing-to-run line lives in the runner (`run_stepped` in `src/bake/steps/runner.py`), so every stepped command with no selected step prints `Nothing to run: no step of <command> is selected.`, exits 0 and adds no tally; `build`, `deploy` and `bd` with no steps now print it too. The builder cannot see the selection, so the line could not live in `test` alone.
- 2026-12-13, implementer: PythonSpace builds each pytest step with `_pytest_step(tests_paths, tier=..., **test_options)`, the seam a project overrides to change every suite's pytest options. Step names are `pytest-unit`, `pytest-integration` and `pytest-e2e`; NodeSpace's is `test-script`, matching `lint-script`.
- 2026-12-13, implementer: `bakefile.py`'s plain `test` override failed ty once the base `test` became stepped, so it moved to a `_pytest_step` override (xdist on, no coverage for e2e). `test-integration` and `test-e2e` stay plain for ticket 05. `examples/python-package/bakefile.py` moved its `-x` override the same way.
