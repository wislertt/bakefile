# 12: Lazy imports for each `bakefile` command

Status: resolved
Blocked by: 03, 09, 11

Spec: [../spec.md](../spec.md), phase 6.

## What to build

Each `bakefile` command imports only what it uses, and the `bakefile` app registers its commands without importing every command's dependencies. Targets come from the baseline report, starting with `bakefile which` and `bakefile --help` not loading pydantic_settings, if the baseline shows that is achievable. Help text, options and output stay the same.

## Acceptance criteria

- [x] One import-budget blocklist test per `bakefile` command (fast tests, from the trace), each listing the heavy modules that command must not load.
- [x] `bakefile --help` and each command's `--help` print the same text as before.
- [x] The end-to-end matrix passes unchanged.
- [x] `bake bench-startup` gain per command recorded in the ticket comments.

## Comments

- 2026-12-06: Deferred per command: `export` imports yaml only in the yaml formatter (`-f yaml`); `env` gets that for free (it reuses export's helpers); `lint` imports `ruff.__main__` and `ty.__main__` inside `run_ruff` and `run_ty_check` (`bake/manage/lint.py`); `init` imports `bake.samples.simple` only when it writes the file. `which`, `find-python`, `add-inline`, `venv`, `run`, `sync`, `lock`, `add` and `pip` had nothing of their own above the bake import. After this, `bakefile which` loads exactly `import bake` plus the thin `bake.cli.bakefile.*` command modules (495 modules at exit, was 515), so registering every command costs nothing heavy and no lazy command loading was needed.
- pydantic_settings for `which` and `--help`: not achievable inside the decided design. Every `bake.*` import runs `bake/__init__.py`, which imports `Bakebook`, and `BakeSettings` (console colours, verbosity, every CLI) is itself a pydantic-settings `BaseSettings`. Avoiding it would need lazy exports in `bake/__init__.py` (rejected in ADR 0018) and `BakeSettings` off `BaseSettings`; left as is. The blocklists pin what is achievable.
- Trace: new `command_end` event (`_bake_launcher.trace.command_end`, emitted by `bakefile`'s `main` in a `finally`) with the modules loaded when the command returns, so a budget covers what the command itself imports, not only registration. The bench shows it as a `command_end` phase (the time from the command returning to process exit); before builds show `-` there, so compare `command_start` before with `command_start` plus `command_end` after.
- Test: `tests/unit/startup/test_bakefile_import_budget.py` runs the installed `bakefile` with `VIRTUAL_ENV=sys.prefix` (one process) on a project-level `bakefile.py` that imports bakelib, one case per command (real runs of `which`, `find-python`, `init`, `lint`, `export`, `env NAME`; `--help` of the rest and of every command, since `sync`, `venv` and the like would change the environment), and checks the `command_end` modules against a blocklist from `bakelib` (the bakebook), `yaml`, `ruff`, `ty`, `bake.samples`, minus what the command needs. Red before the change for every case except `lint`. `bakefile --help` and each command's `--help` (COLUMNS=100) diffed byte for byte before and after: identical.
- Bench, `bake bench-startup -a ref:deb5cc70 -b checkout -s all` (15 rounds, load about 3 to 12, median total ms before, after): `which` 1627, 1660; `find-python` 749, 750; `init` 772, 765; `add-inline` 764, 701; `venv` 856, 801; `run this` 1056, 1053; `lint -b` 1345, 1399; `sync` 1026, 981; `lock` 991, 1006; `pip list` 1122, 1086; `export` 885, 862; `env NAME` 867, 862. The import phase (`first launcher fast`) drops 20 to 80ms for the in-process commands (for example `init` 575 to 494, `venv` 513 to 449, `which` 493 to 448); totals sit inside run-to-run noise. The cut is small because yaml, ruff and ty were the only command-level extras; the rest is `import bake`.
- For ticket 13: `which`'s largest cost is not an import in its process but the probe `<target> -m bake.cli.bake --version` when the target differs (about 730 to 830ms, shown as `first uv` and `#2` phases, since the probe is a traced bake process). A stdlib `importlib.metadata` probe would cut it, but would report a version for a target whose bake cannot import, where today it says "unable to query"; not done here.
