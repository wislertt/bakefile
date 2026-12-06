---
status: accepted
---

# Lazy export for logging only

This amends [ADR 0018](0018-launcher-outside-the-bake-package.md), which rejected lazy exports in `bake/__init__.py`. `logger`, `GCPJsonSink` and `GCPLogKey` are the one exception: they load through a module `__getattr__`, and loguru setup waits until it is needed (`bake/ui/logger/deferred.py`), so a run that logs nothing never imports loguru. That saves about 50ms on `import bake` (482 against 543ms, median of 25 paired runs, measured 2026-12-06 under load). ADR 0018's objection was side effects moving to first use; here the only side effect is logging setup, and it still runs before any output: on the first log record at the active level, or right after loguru loads when a task imports it directly, so that task logs with bake's config, not loguru's default. The three names keep a `TYPE_CHECKING` import for type checkers. Every other public name stays eager.

## Consequences

- `deferred.py` puts a `sys.meta_path` finder in front of the import system until loguru loads, and it changes nothing for modules other than loguru.
