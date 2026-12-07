# 03: The launcher loads `logging` only with `-v`

Status: resolved
Blocked by: None (can start immediately)

Spec: [../spec.md](../spec.md), "Launcher without `logging`".

## What to build

The launcher imports `logging` only when the verbosity asks for log output. Without `-v` its first process loads no logging module; `bake -v` debug output stays the same. The launcher stays stdlib-only (ADR 0018).

## Acceptance criteria

- [x] Blocklist entry in this commit: the launcher's first process loads no `logging` module without `-v`.
- [x] `bake -v <command>` debug output unchanged (existing launcher output tests pass).
- [x] The launcher allowlist test still passes.
- [x] Paired first-process timing before and after recorded in the comments (review measured about 5ms).

## Comments

- 2026-12-06: Done. `target_python.py` no longer imports `logging`; its `logger.debug` resolves to `logging.getLogger("bake.launcher").debug` when `logging` is already in `sys.modules` and to a no-op otherwise. Nothing can print a log before something imports `logging` (no handler exists), so the launcher's first process stays silent as before, and in bake's own process (which imports `logging` first) the records are the same. It returns the bound method rather than wrapping it, so bake's `InterceptHandler` frame walk still reports the original function (`bake.launcher:find_target_python:...`). This covers `-v` too: the first process never shows launcher logs below `-vv`, and `-vv` falls back to bake.
- Blocklist: `test_launcher_first_process_loads_no_logging_without_verbose` in `tests/integration/startup/test_bake_launcher_startup.py` (red before the change: `['logging']`).
- Output: `bake hello`, `bake -v hello`, `bake -vv hello` byte-identical before and after; `bake -vvv hello`'s `bake.launcher` lines identical apart from timestamps and line numbers.
- Modules: importing `_bake_launcher.cli` in a fresh `-I` interpreter loads 66 new modules instead of 83.
- Timing, Python 3.15.2, macOS: 300 paired rounds alternating order, child CPU (`getrusage`) of a fresh `-I` interpreter importing `_bake_launcher.cli`, `.reinvoke` and `.uv`. Before median 58.4ms, after 50.0ms; paired difference median 8.3ms (2.5 to 97.5%: -1.1 to 21.1ms). Machine heavily loaded by other agents' test runs (load average 68 to 137 during the runs), so the interval is wide; consistent with the review's 5ms.
