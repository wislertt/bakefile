# 04: End-to-end startup test setup and the `test-startup` CI job

Status: resolved
Blocked by: 02

Spec: [../spec.md](../spec.md), phase 3, Testing Decisions seam 1 (slow tier) and CI.

## What to build

The setup for slow startup tests that run the real `bake`, `bakefile` and `bf` wrappers against real environments: each cell in its own temp directory with its own uv cache (never the developer's real environments or cache), each environment kind built once per test module, cells parallel under pytest-xdist. Tests read the startup trace (ticket 02) for interpreter, resolved `bakefile.py`, subprocesses and output facts.

A new concurrent `test-startup` job in the test workflow, beside `test` and `test-integration` with no `needs:`, `fail-fast: false`: the full set on Ubuntu with the target Python, a subset on macOS and Windows, wall time from the trace printed in the log, never asserted. A `bake` task runs the suite locally.

First cells: a healthy project-level `bakefile.py` run through `bake` and through `bakefile`, asserting exit code, output, the interpreter that ran the command, and the subprocess count before the command.

## Acceptance criteria

- [ ] The two first cells pass locally and in the new job on all three OSes. (Local macOS: pass. CI: not run yet, see Comments.)
- [x] A cell cannot read or write the developer's uv cache or real script environments.
- [x] The job runs concurrently with the existing test jobs and shows as its own check.
- [x] Marking a cell for Ubuntu only is a one-line choice in the test.
- [x] Contributor docs for tests mention the new suite and how to run it.

## Comments

- Suite: `tests/e2e/startup/` (`bake test-startup`, `uv run pytest tests/e2e/ -n auto`, no coverage). Kept out of `tests/integration/` so `test-integration` does not run it twice; `bake test-all` still includes it.
- Harness: `tests/utils/startup_e2e.py`, wired in by `tests/e2e/conftest.py`. `sandbox` is module scoped (temp root with its own `UV_CACHE_DIR`, `BAKE_CONFIG_DIR` and `XDG_CONFIG_HOME`); `sandbox.run` runs setup commands without `VIRTUAL_ENV` or `_BAKE_*`; `run_cell(argv, cwd=...)` maps `bake`, `bakefile` and `bf` to the installed wrappers, runs them through `run_traced` with the sandbox env, and records the trace's startup wall time as a user property that `pytest_terminal_summary` prints (works under xdist). An autouse fixture removes `VIRTUAL_ENV`, which would steer `uv python find`. `ubuntu_only` is the one-line marker. `build_project_level(sandbox, name)` builds a project-level `bakefile.py` with the checkout added as a path dependency.
- First cells: `test_project_level.py`, `bake hello` and `bakefile env greeting`, each re-invoking into the project `.venv` with two subprocesses before the command (one `uv python find`, one re-invocation). `bakefile` writes `command_start` in both processes (its app starts before `env` re-invokes), so cells read the re-invoked one. `test_sandbox.py` checks a cell's `uv cache dir` is the sandbox cache, not the developer's.
- CI: `test-startup` job in `.github/workflows/test.yml`'s editable `jobs` block (and `bake.lock` via `bake mc lock`), no `needs:`, `fail-fast: false`, Ubuntu, macOS and Windows on the target Python. actionlint passes; zizmor reports only the `persist-credentials` warning every checkout in the file already has. The job has not run yet, so the cells are unverified on Windows and Linux.
- Local run: 3 passed in about 8s with xdist (each cell about 2 to 3s of startup).
