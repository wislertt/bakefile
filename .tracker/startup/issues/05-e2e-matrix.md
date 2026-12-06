# 05: Full end-to-end startup matrix

Status: ready-for-agent
Blocked by: 01, 04

Spec: [../spec.md](../spec.md), phase 3, Testing Decisions seam 1 (slow tier).

## What to build

The startup matrix on the ticket 04 setup, run against today's code so it later proves the launcher and lazy imports changed nothing:

- Bakefile kind: inline (Bakefile-level), project-level, global (`-g`), none.
- Environment state: fresh, healthy, gutted, missing a dependency, stale lock.
- Entry: `bake`, `bakefile`, `bf`, a nested `bake` started from a task.

Cells assert the bug classes from the spec: wrong target Python; wrong `bakefile.py` (with `-C path`, `-C=path`, `-g`, `--file-name`); re-invocation looping or missing; a gutted or missing-dependency environment not healed; pre-run output (`Using:`, the many-script-envs warning, broken-environment and re-sync messages) lost or doubled; wrong exit code, including a failing task's code and 130 on interrupt; `_BAKE_REINVOKED` leaking into a nested `bake`. Not every combination is meaningful: keep the cells that exercise a distinct path, full set on Ubuntu, a representative subset on macOS and Windows.

## Acceptance criteria

- [ ] Every bug class above has at least one cell that would fail if it regressed.
- [ ] Every bakefile kind, environment state and entry appears in at least one cell.
- [ ] Output assertions check each pre-run message appears exactly once.
- [ ] Interrupt is tested on Ubuntu and macOS at least (Windows if a reliable signal exists).
- [ ] The job stays within a few minutes per OS; the timings are noted in the ticket comments.
