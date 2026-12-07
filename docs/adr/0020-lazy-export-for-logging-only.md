---
status: accepted
---

# Lazy export for logging only

This amends [ADR 0018](0018-launcher-outside-the-bake-package.md), which rejected lazy exports in `bake/__init__.py`. `logger`, `GCPJsonSink` and `GCPLogKey` are the one exception: they load through a module `__getattr__`, and loguru setup waits until it is needed (`bake/ui/logger/deferred.py`), so a run that logs nothing never imports loguru. That saves about 50ms on `import bake` (482 against 543ms, median of 25 paired runs, measured 2026-12-06 under load). ADR 0018's objection was side effects moving to first use; here the only side effect is logging setup, and it still runs before any output: on the first log record at the active level, or right after loguru loads when a task imports it directly, so that task logs with bake's config, not loguru's default. The three names keep a `TYPE_CHECKING` import for type checkers. Every other public name stays eager.

## Amendment: `__version__` (2026-12-06)

`bake.__version__` joins the exception: the same `__getattr__` reads it from dist metadata on first access and caches it in the package namespace, so a run that never prints a version (`bake hello`, `bake --help`) does not load `importlib.metadata`'s adapters. `bakelib.__version__` gets its own `__getattr__` for that one name. Both stay in `__all__`, with a `TYPE_CHECKING` declaration, and each package's `__dir__` lists them before first access. Reading a version has no side effect, so ADR 0018's objection does not apply. The review measured `bake hello` at 456 modules instead of 480, about 12ms (95% interval 6 to 18ms, paired); full lazy exports of every `bake` name reached 455 and were no faster, because the CLI modules import nearly all of `bake` anyway. Every other public name stays eager.

[ADR 0022](0022-lazy-exports-in-bakelib.md) later widened bakelib's `__getattr__` to every public name of `bakelib`.

## Consequences

- `deferred.py` puts a `sys.meta_path` finder in front of the import system until loguru loads, and it changes nothing for modules other than loguru.
