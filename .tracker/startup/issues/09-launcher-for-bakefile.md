# 09: Launcher for `bakefile` and `bf`

Status: resolved
Blocked by: 08

Spec: [../spec.md](../spec.md), phase 4, "Launcher".

## What to build

`bakefile` and `bf` point at the launcher too. `bakefile env` and `bakefile export`, the commands that need the target Python, re-invoke through it with `-m bake.cli.bakefile` and print `Using: <path>` once, from the launcher. Every other `bakefile` command (`init`, `lint`, `which`, `uv`, `venv`, `add-inline`, `find-python`, and anything without a known command name) hands over to bake in-process; the fallback rules from ticket 08 apply to `bakefile`'s own options.

## Acceptance criteria

- [x] `bf` and `bakefile` behave identically (end-to-end cells for both).
- [x] `Using:` appears exactly once for `env` and `export`, with and without re-invocation.
- [ ] Commands that do not re-invoke behave as before; the end-to-end matrix passes unchanged.
- [x] Parity cases cover `bakefile`'s options.
- [x] Launcher allowlist holds for `bakefile env` with re-invocation.

## Comments

- 2026-12-06: `bakefile` and `bf` now point at `_bake_launcher.cli:bakefile`. `options.parse_bakefile_args` uses bake's table without `-c`/`--chain`, finds the command where options end, and decides whether it re-invokes: only `env` (each argument before `--` is `-s`, `--secret` or a name, with a name or a non-empty command after `--`) and `export` (its own `-f`, `-o`, `-i`, `-s`, a known format, no positional). Fallback (plain `main()`): bake's rules, plus `-c`, `--help` or `--version` anywhere (bakefile then skips `Using:`), and a `--` or `env` among the options (env scans `sys.argv` for both). Every other command, and an `env` or `export` that bake would reject before loading the bakebook, calls `bake.cli.bakefile.main()` with no resolution or `uv python find` (trace: `launcher` `fast`, reason `in_process`).
- For `env`/`export`: resolve, `find_target_python(..., "bake.cli.bakefile")`; if another interpreter, the many-script-envs warning (against `uv_cache_dir()`, as bakefile did, not the script env's own cache as bake does), then `Using:`, then `reinvoke(-m bake.cli.bakefile)`. Otherwise `main(handover=)`: bakefile's `main` takes the handover like bake's, stores the lookup on `BakefileObject.target_lookup`, and `get_bakebook` uses it, so `uv python find` runs once in one process.
- `Using:` without bake: `_bake_launcher/output.py` writes plain text when rich would not see a terminal (no `GITHUB_ACTIONS`, `TTY_COMPATIBLE`, `FORCE_COLOR` or tty, and no `:name:` emoji code in the path); otherwise it imports rich alone with `bake.ui.console.err`'s settings (about 30ms, not all of bake). `test_launcher_output.py` compares it byte for byte with bake's `console.echo` across those variables. `LauncherSettings` gains `github_actions` (pydantic bool rules; anything else falls back).
- `create_bakefile_app(obj)` was pulled out of bakefile's `main` so the parity test parses against the real app.
- Tests: 60 `bakefile` parity cases (`test_launcher_parser_parity.py`, against the get-bakefile-object parse, the bakefile group parse, the command's own parse and `_parse_env_input`); fast-tier runs in `test_bake_launcher_startup.py` (env and export re-invoke `-m bake.cli.bakefile` with stdlib-only first-process modules, `Using:` once, `bf` output identical, `-vv` fallback, env in the target Python in one process, `which` in one process). E2E: `test_bakefile_inside_the_project_venv_runs_in_one_process` (every OS), `test_bf_is_bakefile` now compares with `bakefile`, `test_bakefile_export_prints_using_once`; `test_project_level.py` now expects `command_start` only from the re-invoked process (ticket 05's note: the first process no longer starts the bakefile app for env).
- Results on macOS: `tests/unit/startup`, `tests/unit/bake/cli`, `tests/unit/bake/manage` 980 passed; `test_reinvocation.py` and `test_launcher_in_wheel.py` 10 passed; `STARTUP_E2E_FULL=1 bake test-startup` 47 passed. The end-to-end criterion stays open until CI runs Ubuntu, macOS and Windows.
- `bake bench-startup -a ref:05ecd5a4 -b checkout -s all`, median total ms (before, after), load about 6: `bakefile env NAME` 1558, 781; `bakefile export` 1571, 831; the first process's own work drops from about 520ms (`start` plus the bakefile app) to about 100ms. Commands without the bakebook are unchanged within noise (`which` 1596, 1557; `find-python` 729, 749; `init` 696, 702; `lint -b` 1364, 1371): their bake import moved from `start` (about 550ms to 80ms) into `first launcher fast` (about 470ms), which is ticket 12's target. `bake` scenarios unchanged within noise.
