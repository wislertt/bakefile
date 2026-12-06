# 05: Full end-to-end startup matrix

Status: resolved
Blocked by: 01, 04

Spec: [../spec.md](../spec.md), phase 3, Testing Decisions seam 1 (slow tier).

## What to build

The startup matrix on the ticket 04 setup, run against today's code so it later proves the launcher and lazy imports changed nothing:

- Bakefile kind: inline (Bakefile-level), project-level, global (`-g`), none.
- Environment state: fresh, healthy, gutted, missing a dependency, stale lock.
- Entry: `bake`, `bakefile`, `bf`, a nested `bake` started from a task.

Cells assert the bug classes from the spec: wrong target Python; wrong `bakefile.py` (with `-C path`, `-C=path`, `-g`, `--file-name`); re-invocation looping or missing; a gutted or missing-dependency environment not healed; pre-run output (`Using:`, the many-script-envs warning, broken-environment and re-sync messages) lost or doubled; wrong exit code, including a failing task's code and 130 on interrupt; `_BAKE_REINVOKED` leaking into a nested `bake`. Not every combination is meaningful: keep the cells that exercise a distinct path, full set on Ubuntu, a representative subset on macOS and Windows.

## Acceptance criteria

- [x] Every bug class above has at least one cell that would fail if it regressed.
- [x] Every bakefile kind, environment state and entry appears in at least one cell.
- [x] Output assertions check each pre-run message appears exactly once.
- [ ] Interrupt is tested on Ubuntu and macOS at least (Windows if a reliable signal exists). (Local macOS: pass. Ubuntu: needs CI. Windows: skipped, see Comments.)
- [ ] The job stays within a few minutes per OS; the timings are noted in the ticket comments. (Local timings only; CI timings not measured yet.)

## Comments

- Cells, one module per area in `tests/e2e/startup/`: `test_inline.py` (fresh, healthy, gutted, missing a dependency, header ahead of its lock, `bakefile env`, many-script-envs warning), `test_project_states.py` (in the project venv in one process, `bf`, fresh, gutted, missing a user dependency, `uv.lock` behind `pyproject.toml`, the warning with `bake` and with `bakefile`), `test_bakefile_selection.py` (`-C path`, `--chdir=path`, `-C=path`, `--file-name`, `-g` with `bake` and `bakefile`, the global fallback), `test_no_bakefile.py`, `test_exit_codes.py` (a failing task's code through re-invocation and in one process, Ctrl+C 130 both ways) and `test_nested.py` (a nested `bake` from a raw subprocess and from `ctx.run`). 36 cells; 20 run on every OS, 16 are `@ubuntu_only`.
- Harness additions in `tests/utils/startup_e2e.py`: `own_sandbox` (a function-scoped sandbox for cells that gut or drop packages), `run_cell(env=, sandbox=)`, `build_inline`, `MATRIX_BAKEFILE`, `interrupt_cell` (SIGINT to the process group, as a terminal's Ctrl+C), `gut`, `drop_package`, `script_env_of`, `venv_command`, `many_script_envs`, `echoed`. `STARTUP_E2E_FULL=1` runs the Ubuntu-only cells on any OS.
- Today's behaviour pinned on purpose, not fixed: `-C=path` means the folder `=path` (click short option), so it fails with `Directory not found: =path`; a stale lock (inline header or `pyproject.toml` ahead of the lock) fails once with "Failed to load bakebook after dependency sync", since the frozen re-sync keeps the stale lock; a gutted project `.venv` is reported ("Re-invoked CLI failed"), not re-synced, unlike a script environment.
- Mutation checks: with ticket 01's marker removal undone, the raw nested cell fails; with the 130 in `_run_cli` changed to 1, the interrupt cell fails.
- Windows: Ctrl+C cells are skipped (`os.killpg` and process-group SIGINT have no reliable Windows equivalent; `CTRL_C_EVENT` needs a shared console).
- Local timings (macOS, `-n auto`): the every-OS subset ran in 27s (20 passed, 16 skipped), the full matrix with `STARTUP_E2E_FULL=1` in 39s (36 passed). Slowest cells are the heals and the fresh builds (8 to 12s each). After merging `startup` (tickets 03, 06, 07): every-OS subset 31s (20 passed, 22 skipped), full matrix 61s (42 passed, with the version pairs). CI runners have fewer cores, so expect more; not measured yet.
- Merge note: `build_inline` takes `bakefile=` as a keyword, like ticket 06's `build_project_level`.
