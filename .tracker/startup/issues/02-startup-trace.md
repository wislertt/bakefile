# 02: Startup trace and the first test through the real command

Status: resolved
Blocked by: None (can start immediately)

Spec: [../spec.md](../spec.md), phase 2, "Startup trace" and Testing Decisions seam 1.

## What to build

An internal, undocumented `_BAKE_STARTUP_TRACE=<file>` that makes every process of a run (first process and re-invoked process) append JSON lines to the file, each tagged with process id and role. It records named startup phases with timestamps, every subprocess started before the command runs (argv and purpose: probe, uv call, re-invocation), the resolved `bakefile.py`, book and invocation directory, the interpreter that runs the command, and the set of loaded module names at handover (or in-process start) and at command start. Off by default and free when off. The writer is a small stdlib-only helper, so the launcher (ticket 07) can use it without importing `bake`.

Plus the first test through seam 1: a fast unit-suite test that runs the installed `bake --help` wrapper (not `python -m bake.cli.bake`) in the repo's own environment with the trace on, and asserts on the trace. This is the tracer bullet the import-budget and subprocess-count tests build on, with a small shared helper that runs a command and returns the parsed trace.

## Acceptance criteria

- [x] With the env var unset, no file is written and no trace code imports anything beyond the stdlib.
- [x] A run with re-invocation produces lines from both processes, told apart by role.
- [x] The fast test asserts, for `bake --help` in the repo environment: no re-invocation, `uv python find` started the expected number of times, the command ran under the repo environment's interpreter, the resolved `bakefile.py` is the repo's.
- [x] The test runs in the integration suite on Ubuntu, macOS and Windows in CI (moved out of the unit suite after review, since it spawns real processes).
- [x] Wall-time fields are never asserted.

## Comments

- Trace writer: `src/_bake_launcher/trace.py` (stdlib only). `_bake_launcher` is now a package in the wheel's `module-name` list, with an empty `__init__.py` for ticket 07 to fill. API: `phase`, `subprocess_started(argv, purpose)` (`probe`, `uv`, `reinvoke`), `resolved`, `handover(mode)` (`reinvoke` or `in_process`, with modules), `command_start()` (`python`, `prefix`, modules). Each line has `event`, `pid`, `role` (`first` or `reinvoked`, read from `_BAKE_REINVOKED` at import) and `time`. `ENV__BAKE_STARTUP_TRACE` and `ENV__BAKE_REINVOKED` now live there; `bake.utils.settings` re-exports them, so importing settings loads the writer before ticket 01's marker removal runs.
- Call sites: `bake/cli/bake/main.py` and `bake/cli/bakefile/main.py` (phase, resolved, command_start), `bake/cli/common/obj.py` (in-process handover), `bake/cli/common/reinvocation.py` (reinvoke handover and subprocess), `bake/manage/find_python.py` (`_run_uv` and `_probe` wrappers trace every uv call and probe).
- Shared test helper: `tests/utils/startup_trace.py`. `run_traced(argv, cwd=..., env=...)` returns a `TracedRun` (`events`, `one`, `roles`, `subprocesses(purpose)`, `uv_python_finds`); `installed_command("bake")` gives the `[project.scripts]` wrapper beside `sys.executable`. It strips inherited `_BAKE_*` variables.
- Tests: `tests/unit/startup/test_bake_help_startup.py` (seam 1 fast tier, `bake --help` in the repo env), `tests/unit/startup/test_trace_writer.py` (off writes nothing, stdlib only, roles), and `test_reinvocation_traces_both_processes` in `tests/integration/fixtures/bake/test_reinvocation.py` (a real re-invocation, both roles).
- A nested `bake` from a task does not inherit `_BAKE_STARTUP_TRACE` (`_prepare_subprocess_env` strips `_BAKE_*`), so ticket 05's nested cells must pass it in explicitly.
