# 08: Launcher for `bake`

Status: resolved
Blocked by: 05, 06, 07

Spec: [../spec.md](../spec.md), phase 4, "Launcher" and Testing Decisions seam 2; [ADR 0018](../../../../docs/adr/0018-launcher-outside-the-bake-package.md).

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

- [x] Parity test: a fixed list of argument cases through both the launcher's parser and bake's typer parse gives the same fast-path or fallback decision, and on the fast path the same chdir, file name, book and `-g`.
- [x] Launcher allowlist (fast test, from the trace): on the fast path with re-invocation, the first process loads only stdlib modules plus the launcher.
- [x] Fast test: the in-process path starts `uv python find` once.
- [ ] The full end-to-end matrix (05) and version pairs (06) pass unchanged.
- [x] `python -m bake.cli.bake` and `from bake import ...` still work.
- [x] `bake bench-startup` shows the gain against the baseline; the numbers go in the ticket comments.
- [x] ADR 0018 status set to `accepted`.

## Comments

- 2026-12-06: `bake` now points at `_bake_launcher.cli:bake`. New stdlib modules in `src/_bake_launcher/`: `options.py` (click's parse rules for `-C`/`--chdir`, `-f`/`--file-name`, `-b`/`--book-name`, `-g`, `-v`, `-c`, `-n`, `--log-pretty`/`--no-log-pretty`, short clusters and `--`; `--help` and `--version` stripped as bake does; Windows expansion copied from click), `settings.py` (global dir, warn limit and color from the environment, case-insensitive like pydantic-settings), `uv.py` (`find_uv_bin` copied from the `uv` package without importing it, using `importlib.util.find_spec`; a runner with the environment bake's `run()` gives a captured uv call: `_BAKE_*` stripped, `_BAKE_NESTED`, `FORCE_COLOR`/`CLICOLOR_FORCE` unless `NO_COLOR`, progress off), `reinvoke.py` (re-invocation, import check, re-sync and retry, broken-environment error; bake's `_reinvoke_with_detected_python` now calls it, so there is one copy), `script_envs.py` (`uv_cache_dir`, `count_script_envs`, re-exported by `bake.manage.script_envs`), `handover.py` and `cli.py`. `ENV__BAKE_NESTED` and `INTERNAL_ENV_PREFIX` moved to `_bake_launcher.trace`, re-exported by settings.
- Flow: parse, read settings, resolve, `find_target_python`. When the target Python is not `sys.executable`, the launcher traces `resolved`, prints the many-script-envs warning (importing bake only when the count reaches the limit) and re-invokes. Otherwise (same Python, no `bakefile.py`, or `.python` None, which needs a heal) it calls `bake.cli.bake.main(handover=Handover(resolution, lookup))` in-process. bake reuses the resolution and passes the lookup to `find_python_path(lookup=)`, so `uv python find` runs once, also on the fresh and gutted heal paths.
- Fallback (plain `main()`, today's path): an option outside the set, `--bake-log`, `-vv` or more, bad forms such as `--global=x` or a missing value, `-g` with `-C`, a bad `--file-name`, `_BAKE_REINVOKED` or `BAKE_LOG` set, `BAKE_LOG_VERBOSITY` above 1, a `.env` in the cwd that names a setting the launcher reads, a bad `-C` (so `-C=path` still prints `Directory not found: =path`), a bad inline header, a missing uv binary, or any other exception before the handover. Ctrl+C during the decision exits 130. Trace: a `launcher` event with `path` (`fast` or `fallback`) and `reason`; the bench labels it `first launcher fast`.
- Tests: `tests/unit/startup/test_launcher_parser_parity.py` (57 cases against bake's typer parse), `test_bake_launcher_startup.py` (a temp project whose `.venv` reuses the repo's packages through a `.pth`, so a real re-invocation runs in the unit suite: same argv contract, first-process modules all stdlib, `-vv` falls back), `test_launcher_settings.py`, and `test_bake_help_takes_the_launcher_fast_path`. The import budget now covers every launcher module. The mocked reinvoke tests patch `_bake_launcher.reinvoke.subprocess.run`.
- Results on macOS: `tests/unit` 4522 passed; `STARTUP_E2E_FULL=1 bake test-startup` 42 passed with no cell changed. The end-to-end criterion stays open until CI runs it on Ubuntu, macOS and Windows.
- `bake bench-startup -a ref:b9c7190e -b checkout -s all`, 15 rounds, median total in ms (before, after): inline 1137, 688; project-level 1693, 928; Global 1927, 1035; `--help` with bakelib 1966, 1263; bakelib `hello` 1934, 1224; `--help` in this repo 2340, 1475. The first process (`start`) drops from 460 to 570ms to 72 to 90ms; the launcher's own work is about 10ms plus `uv python find` and the probe. `bakefile` commands are unchanged within noise (ticket 09). Other worktrees loaded the machine, so read the numbers as shares.
- For ticket 09: add `bakefile()` beside `bake()` in `cli.py` and point `bakefile` and `bf` at it. The option table in `options.py` is bake's (bakefile has no `-c`), so give bakefile its own table and parity cases against its parse. `reinvoke()` already takes `cli_module`. `Using:` is still printed by bake's bakefile callback; for `env` and `export` the launcher must print it before re-invoking.
