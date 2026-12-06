# 04: `bakefile which` reads the version from metadata

Status: ready-for-agent
Blocked by: None (can start immediately)

Spec: [../spec.md](../spec.md), "`bakefile which`".

## What to build

`bakefile which` probes the target Python with a stdlib snippet run in isolated mode that prints the `bakefile` dist version from `importlib.metadata` and the Python version, and builds the same version line as today. The line now means "bakefile is installed there at this version", not "its CLI starts". When the metadata lookup fails, it falls back to today's `-m bake.cli.bake --version` probe; "unable to query" still appears when both fail.

## Acceptance criteria

- [ ] Output for the unified, switch, no-bakefile and no-target cases unchanged (existing `which` tests pass).
- [ ] Unit tests for the metadata probe, the fallback, and both failing.
- [ ] Trace test: with bakefile installed in the target, `bakefile which` starts no `bake.cli` process.
- [ ] `bakefile which` before and after with `bake bench-startup` recorded in the comments (review measured about 0.88s saved).

## Comments
