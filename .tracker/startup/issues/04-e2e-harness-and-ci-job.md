# 04: End-to-end startup test setup and the `test-startup` CI job

Status: ready-for-agent
Blocked by: 02

Spec: [../spec.md](../spec.md), phase 3, Testing Decisions seam 1 (slow tier) and CI.

## What to build

The setup for slow startup tests that run the real `bake`, `bakefile` and `bf` wrappers against real environments: each cell in its own temp directory with its own uv cache (never the developer's real environments or cache), each environment kind built once per test module, cells parallel under pytest-xdist. Tests read the startup trace (ticket 02) for interpreter, resolved `bakefile.py`, subprocesses and output facts.

A new concurrent `test-startup` job in the test workflow, beside `test` and `test-integration` with no `needs:`, `fail-fast: false`: the full set on Ubuntu with the target Python, a subset on macOS and Windows, wall time from the trace printed in the log, never asserted. A `bake` task runs the suite locally.

First cells: a healthy project-level `bakefile.py` run through `bake` and through `bakefile`, asserting exit code, output, the interpreter that ran the command, and the subprocess count before the command.

## Acceptance criteria

- [ ] The two first cells pass locally and in the new job on all three OSes.
- [ ] A cell cannot read or write the developer's uv cache or real script environments.
- [ ] The job runs concurrently with the existing test jobs and shows as its own check.
- [ ] Marking a cell for Ubuntu only is a one-line choice in the test.
- [ ] Contributor docs for tests mention the new suite and how to run it.
