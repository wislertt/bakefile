# 11: Deferrals in `bake`

Status: ready-for-agent
Blocked by: 03, 05

Spec: [../spec.md](../spec.md), phase 6.

## What to build

`import bake` stops installing `rich.traceback` and setting up loguru up front: each happens when first needed (an exception to render, the first log record or logging setup call). Typer stays. Other deferrals the baseline report shows as worthwhile and safe can join. Import side effects that move later (settings reading env, logging setup) must not change output.

## Acceptance criteria

- [ ] Import-budget blocklist (fast test): `bake --help` in the repo environment does not load `rich.traceback`, and loguru is not configured before it is needed; entries added in this commit.
- [ ] Rich tracebacks and log output look the same as before when they do appear (existing tests plus an end-to-end cell with a failing task).
- [ ] The end-to-end matrix passes unchanged.
- [ ] `bake bench-startup` gain recorded in the ticket comments.
