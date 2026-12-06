# 04: `bakefile which` reads the version from metadata

Status: resolved
Blocked by: None (can start immediately)

Spec: [../spec.md](../spec.md), "`bakefile which`".

## What to build

`bakefile which` probes the target Python with a stdlib snippet run in isolated mode that prints the `bakefile` dist version from `importlib.metadata` and the Python version, and builds the same version line as today. The line now means "bakefile is installed there at this version", not "its CLI starts". When the metadata lookup fails, it falls back to today's `-m bake.cli.bake --version` probe; "unable to query" still appears when both fail.

## Acceptance criteria

- [x] Output for the unified, switch, no-bakefile and no-target cases unchanged (existing `which` tests pass).
- [x] Unit tests for the metadata probe, the fallback, and both failing.
- [x] Trace test: with bakefile installed in the target, `bakefile which` starts no `bake.cli` process.
- [x] `bakefile which` before and after with `bake bench-startup` recorded in the comments (review measured about 0.88s saved).

## Comments

### Before and after (2026-12-06)

`bake bench-startup -s bakefile-which -a ref:HEAD -b checkout -n 15` (HEAD `96052d4a` against the change in the working tree), macOS, Python 3.15.2, 8 cores. Other agents were running test suites at the same time: load average 24 at the start and 81 at the end, so the absolute numbers are inflated and p90 is wide. The paired rounds still show the cut:

| phase (ms)                                | before median (p10 to p90) | after median (p10 to p90) |
| ----------------------------------------- | -------------------------- | ------------------------- |
| total                                     | 3337 (2232 to 7083)        | 1578 (1430 to 3917)       |
| first uv (includes the probe)             | 1520 (878 to 3270)         | 359 (197 to 571)          |
| second process (main to command_start #2) | about 190 over five phases | none                      |

The second traced process (`first main #2` to `first command_start #2`) is gone. Median saving under this load is about 1.76s; the review's 0.88s was measured on a quiet machine.

The metadata probe runs `<target> -I -c <snippet>`: it reads the `bakefile` dist version with `importlib.metadata`, finds the `bake` package folder with `importlib.util.find_spec` (no import), and prints the same `bakefile <version> from <bake root> (python <pyver>)` line as `bake --version`. Any failure (no metadata, no `bake` package, unparsable output) falls back to the `-m bake.cli.bake --version` probe, then `bake.cli.bakefile`.
