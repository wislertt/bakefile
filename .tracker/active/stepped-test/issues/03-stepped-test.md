# 03: `test` becomes a stepped command

Status: ready-for-agent

**What to build:** In a Python or Node project, `bake test` runs the unit suite as a stepped command: `-s` adds integration, `-a` runs all, `--tier X` runs one suite, `--plan` lists the steps. A passing pytest step keeps pytest's default output (dots, pass count, coverage table, `--durations`). A project with no tests is told there is nothing to run and gets exit 0. See the spec's Implementation Decisions on the base Space, `--durations`, "nothing to run", PythonSpace and NodeSpace.

**Blocked by:** 02

- [ ] The base Space's `test` is a stepped command built by `_get_test_steps(**options)`, with phases `prepare` then `test`, tiers `unit`, `integration`, `e2e` and default `unit`, and no steps of its own
- [ ] `test` takes `--durations` (`-d`) and passes it to the builder as an option
- [ ] With no step selected, `test` prints a nothing-to-run message in the style of the other stepped messages and exits 0
- [ ] PythonSpace adds a pytest step per test folder that exists: unit (`tests/unit/`, or `tests/` when there is none), integration, e2e; each runs pytest with what `_test` builds today (coverage, markers, xdist when installed, `--durations`), with `fold=False`
- [ ] NodeSpace's package.json test script is a unit step with `fold=False`; a project without the script gets no step
- [ ] PythonSpace's existing plain `test-integration` and `test-all` still work (ticket 04 replaces them)
- [ ] Tests at the CLI seam (Space on `tmp_path`, `ctx.run` mocked) show which commands run for `test`, `-s`, `-a`, `--tier integration` and `--durations 5`, that a missing folder adds no step, and the exit-0 message
- [ ] The Spaces docs page lists the test steps next to the lint steps
