# 01: Read `__version__` only when asked, in `bake` and `bakelib`

Status: ready-for-agent
Blocked by: None (can start immediately)

Spec: [../spec.md](../spec.md), "Lazy version reads".

## What to build

`bake.__version__` and `bakelib.__version__` are read from dist metadata on first access and cached, instead of at import. A run that never prints a version (`bake hello`, `bake --help`) no longer loads `importlib.metadata`'s adapters. `bake` reuses the module `__getattr__` that ADR 0020 added for the logging names; bakelib gets its own for this one name. Both names stay in `__all__` and the `TYPE_CHECKING` block. ADR 0020 is amended to add `__version__`, with the measured saving; every other public name of `bake` stays eager.

## Acceptance criteria

- [ ] `bake --version`, `bakefile --version`, `bake.__version__`, `bakelib.__version__` and `from bake import __version__` return the same value as before.
- [ ] Blocklist entry in this commit: a `bake hello` and a `bake --help` (plain and bakelib `bakefile.py`) do not load dist metadata.
- [ ] ty passes; star imports and `dir()` still list `__version__`.
- [ ] ADR 0020 amended.
- [ ] Module counts and a paired timing for `bake hello` before and after recorded in the comments (review measured 480 to 456 modules, about 12ms).

## Comments
