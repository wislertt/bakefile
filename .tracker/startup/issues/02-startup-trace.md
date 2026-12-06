# 02: Startup trace and the first test through the real command

Status: ready-for-agent
Blocked by: None (can start immediately)

Spec: [../spec.md](../spec.md), phase 2, "Startup trace" and Testing Decisions seam 1.

## What to build

An internal, undocumented `_BAKE_STARTUP_TRACE=<file>` that makes every process of a run (first process and re-invoked process) append JSON lines to the file, each tagged with process id and role. It records named startup phases with timestamps, every subprocess started before the command runs (argv and purpose: probe, uv call, re-invocation), the resolved `bakefile.py`, book and invocation directory, the interpreter that runs the command, and the set of loaded module names at handover (or in-process start) and at command start. Off by default and free when off. The writer is a small stdlib-only helper, so the launcher (ticket 07) can use it without importing `bake`.

Plus the first test through seam 1: a fast unit-suite test that runs the installed `bake --help` wrapper (not `python -m bake.cli.bake`) in the repo's own environment with the trace on, and asserts on the trace. This is the tracer bullet the import-budget and subprocess-count tests build on, with a small shared helper that runs a command and returns the parsed trace.

## Acceptance criteria

- [ ] With the env var unset, no file is written and no trace code imports anything beyond the stdlib.
- [ ] A run with re-invocation produces lines from both processes, told apart by role.
- [ ] The fast test asserts, for `bake --help` in the repo environment: no re-invocation, `uv python find` started the expected number of times, the command ran under the repo environment's interpreter, the resolved `bakefile.py` is the repo's.
- [ ] The test runs in the unit suite on every Python and OS in CI.
- [ ] Wall-time fields are never asserted.
