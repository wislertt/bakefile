# 11: Deferrals in `bake`

Status: resolved
Blocked by: 03, 05

Spec: [../spec.md](../spec.md), phase 6.

## What to build

`import bake` stops installing `rich.traceback` and setting up loguru up front: each happens when first needed (an exception to render, the first log record or logging setup call). Typer stays. Other deferrals the baseline report shows as worthwhile and safe can join. Import side effects that move later (settings reading env, logging setup) must not change output.

## Acceptance criteria

- [x] Import-budget blocklist (fast test): `bake --help` in the repo environment does not load `rich.traceback`, and loguru is not configured before it is needed; entries added in this commit.
- [x] Rich tracebacks and log output look the same as before when they do appear (existing tests plus an end-to-end cell with a failing task).
- [x] The end-to-end matrix passes unchanged.
- [x] `bake bench-startup` gain recorded in the ticket comments.

## Comments

- 2026-12-06: `rich.traceback` loads only where a traceback is drawn: `BakefileObject._print_bakebook_error` imports it there, and the repo's `scripts/demo/meta.py` imports `typer.rich_utils` (which pulls `rich.traceback`, `rich.markdown`, pygments) only in its error branch. On `--help`, typer still loads `rich_utils` (and so `rich.markdown` and `rich.traceback`) to render the help, after `command_start`; that is typer's, not deferrable from bake.
- loguru: no `bake` module imports it at load. The loguru-free parts moved to `bake/ui/logger/keys.py` (`LogKey`, `LogKeyMixin`, `UNPARSABLE_LINE`, `LogType`) and `deferred.py` (`reset_all_logging_states`); `utils.py` re-exports them. `bake.logger`, `bake.GCPJsonSink`, `bake.GCPLogKey` (and the same names on `bake.ui.logger`) resolve through module `__getattr__`. `parse_bake_log` uses loguru's fixed SUCCESS 25 and TRACE 5 (already pinned by `test_level_numbers_match_loguru`).
- `BakeSettings.setup_bake_logging` (the CLI and `Bakebook.setup_logging`) now calls `setup_logging_when_needed`: if loguru is already imported it sets up at once, as before; otherwise it installs a stdlib root handler at the level floor that runs the real setup on the first record that reaches it, plus a one-shot `sys.meta_path` finder that runs it right after anything imports loguru (a task's own `from loguru import logger` gets bake's config, not loguru's default DEBUG sink). `InterceptHandler` skips `deferred.py` frames so the caller location stays right. `bake.ui.logger.setup_logging()` called directly still sets up at once and cancels a pending setup.
- Tests: blocklist in `tests/unit/startup/test_bake_help_startup.py` (`rich.traceback`, `loguru` not in `command_start` modules of `bake --help` in the repo); fresh-interpreter tests in `tests/unit/bake/ui/logger/test_deferred_setup.py` (silent run never imports loguru, first stdlib record and a later loguru import log with the config and the caller); e2e `tests/e2e/startup/test_output.py` (a crashing task's rich traceback, a silent and a `-vv` run of a task logging through stdlib and a lazily imported loguru). The e2e cells and the output unit tests pass on `b9c7190e` too, so they pin unchanged output. `STARTUP_E2E_FULL=1 bake test-startup`: 45 passed.
- Bench (`-a ref:b9c7190e -b checkout`, 15 rounds, machine load about 7, median ms, read as shares): project `bake hello` 826 to 754, `bake --help` bakelib 1135 to 1044, `bake --help` in this repo 1658 to 1505; bakelib `bake hello` 1345 to 1453 (inside noise, p10 952 to 848). Deterministic, from `-X importtime`: each `bake` process loads 55 fewer modules (528 to 473); loguru (16 to 40ms) and `rich.traceback` with pygments (15 to 38ms) are gone from both the first and the re-invoked process.
