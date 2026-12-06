# 01: Read `__version__` only when asked, in `bake` and `bakelib`

Status: resolved
Blocked by: None (can start immediately)

Spec: [../spec.md](../spec.md), "Lazy version reads".

## What to build

`bake.__version__` and `bakelib.__version__` are read from dist metadata on first access and cached, instead of at import. A run that never prints a version (`bake hello`, `bake --help`) no longer loads `importlib.metadata`'s adapters. `bake` reuses the module `__getattr__` that ADR 0020 added for the logging names; bakelib gets its own for this one name. Both names stay in `__all__` and the `TYPE_CHECKING` block. ADR 0020 is amended to add `__version__`, with the measured saving; every other public name of `bake` stays eager.

## Acceptance criteria

- [x] `bake --version`, `bakefile --version`, `bake.__version__`, `bakelib.__version__` and `from bake import __version__` return the same value as before.
- [x] Blocklist entry in this commit: a `bake hello` and a `bake --help` (plain and bakelib `bakefile.py`) do not load dist metadata.
- [x] ty passes; star imports and `dir()` still list `__version__`.
- [x] ADR 0020 amended.
- [x] Module counts and a paired timing for `bake hello` before and after recorded in the comments (review measured 480 to 456 modules, about 12ms).

## Comments

### 2026-12-06: implemented

`bake.__version__` and `bakelib.__version__` load through module `__getattr__` and cache on first access; `bake.cli.utils.version` imports `importlib.metadata` inside `_get_version`. Each package has a `__dir__` returning its globals plus `__all__`, so `dir()` lists `__version__` (and bake's logging names) before first access. Blocklist: `tests/integration/startup/test_version_deferred.py` checks `importlib.metadata._adapters` is not loaded at `command_start` for `bake hello` and `bake --help`, with a plain and a bakelib `bakefile.py`. `importlib.metadata` itself still loads (pydantic's plugin loader), so the entry names the adapters. `--version` output for `bake` and `bakefile`, `bake.__version__`, `bakelib.__version__` and `from bake import __version__` compared equal against the pre-change tree.

Measured on Python 3.15.2, macOS, `python -m bake.cli.bake` in a fixture project with the before and after `src` trees on `PYTHONPATH`, 40 paired rounds in random order, median child CPU (user + sys). Modules counted at `command_start`. The machine was heavily loaded by other agents' test runs (load average 23 to 65 on 8 cores), so the timing intervals are wide and all cross zero; the module counts are deterministic.

| Case                  | Modules    | CPU median   | Paired diff median (2.5 to 97.5%) |
| --------------------- | ---------- | ------------ | --------------------------------- |
| plain `bake hello`    | 479 to 455 | 318 to 301ms | 20.7ms (-11.8 to 82.1)            |
| plain `bake --help`   | 479 to 455 | 409 to 396ms | 9.7ms (-35.7 to 44.3)             |
| bakelib `bake hello`  | 574 to 568 | 452 to 446ms | 7.4ms (-43.1 to 30.1)             |
| bakelib `bake --help` | 574 to 568 | 516 to 511ms | 3.9ms (-29.9 to 49.1)             |

The plain case matches the review (24 modules). A bakelib run saves only 6, because `http.client` already loads `email` there; ticket 2 should free the rest.
