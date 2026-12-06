# 08: Launcher for `bake`

Status: ready-for-agent
Blocked by: 05, 06, 07

Spec: [../spec.md](../spec.md), phase 4, "Launcher" and Testing Decisions seam 2; [ADR 0018](../../../docs/adr/0018-launcher-outside-the-bake-package.md).

## What to build

`bake` points at the launcher, so its first process decides with the standard library only and imports `bake` only when it must.

- Parser: a stdlib parser for `-C`/`--chdir` (separate value and `=` forms), `-g`, `--file-name`, `--book-name`, `-v` counts, `--`, and where bake options end and the command begins, after the same Windows argument expansion bake does.
- Fallback: any unrecognised option before the command name, any ambiguous parse, or `-vv` and more imports `bake` and runs today's path unchanged.
- Re-invocation: `<target Python> -P -m bake.cli.bake <original args>` with `_BAKE_REINVOKED=1`, the same contract as today.
- Already in the target Python: import bake and run in-process, passing the resolution and target Python already found, so `uv python find` runs once; `_BAKE_REINVOKED` is not set in the environment.
- No `bakefile.py`: hand over to bake in-process.
- Pre-run output (the many-script-envs warning, errors) printed by the launcher through a lazy `bake.ui` import, identical text and styling.
- Failed run: today's import check, re-sync and single retry, then the broken-environment error, importing the needed `bake` modules on that path only; existing mocked tests retargeted.
- Exit codes passed through; interrupt exits 130.

## Acceptance criteria

- [ ] Parity test: a fixed list of argument cases through both the launcher's parser and bake's typer parse gives the same fast-path or fallback decision, and on the fast path the same chdir, file name, book and `-g`.
- [ ] Launcher allowlist (fast test, from the trace): on the fast path with re-invocation, the first process loads only stdlib modules plus the launcher.
- [ ] Fast test: the in-process path starts `uv python find` once.
- [ ] The full end-to-end matrix (05) and version pairs (06) pass unchanged.
- [ ] `python -m bake.cli.bake` and `from bake import ...` still work.
- [ ] `bake bench-startup` shows the gain against the baseline; the numbers go in the ticket comments.
- [ ] ADR 0018 status set to `accepted`.
