---
status: accepted
---

# Lazy exports in bakelib

This amends [ADR 0018](0018-launcher-outside-the-bake-package.md), whose first rejected option was lazy exports in `bake/__init__.py`. The rejection stands for `bake`; bakelib takes the option. Every public name of the top-level `bakelib` package loads on first access through a module `__getattr__` (PEP 562): a table maps each name to its defining module, and the value is cached in the package namespace, so later lookups skip `__getattr__`. A `TYPE_CHECKING` block keeps one real import per public name for type checkers and editors, `__all__` stays, and `__dir__` lists every public name before first access. A bakelib `bakefile.py` then loads only the Spaces and Bakebooks it imports. ADR 0018's objection was side effects moving to first use; bakelib's modules define classes and constants and have no import side effect, and an import error from one part (the same exception and message) now surfaces when that part is used. In ticket 06 of the lean startup spec (2026-12-06, 40 paired rounds under load 17 to 33, lazy imports off), a `bake hello` whose `bakefile.py` imports `PythonLibSpace` went from 542 to 502 modules on Python 3.14 and saved 47ms of CPU (95% interval 41 to 52ms), 36ms on 3.15 (35 to 40ms); one importing six names (four Spaces, `CleanUtils`, `SecretUtils`) went from 542 to 519 modules and saved 28ms (19 to 37ms), 23ms on 3.15 (20 to 26ms).

Lazy exports serve Python 3.11 to 3.14. On a 3.15+ target, [ADR 0021](0021-pep-810-lazy-imports-with-a-filter.md) (proposed) would load bakelib's modules on first use anyway, since `bakelib` is in its filter's allowlist (338 modules for a bakelib `bake hello` against 573 eager, in ticket 05); the two are compatible, and lazy exports add little there.

## Considered Options

- **Lazy exports in `bake` too**: rejected. The review measured one module saved on `bake hello` (the CLI modules import nearly all of `bake` anyway), and 7 of 46 public names and 8 submodules failed on import cycles when imported first in a fresh interpreter. bakelib passed all 154 import-first cases. `bake` stays eager apart from [ADR 0020](0020-lazy-export-for-logging-only.md)'s names.
- **`lazy_loader` or a `.pyi` stub**: rejected. A dependency or a second file to keep in step for a table of about 65 names; the hand-written table with `TYPE_CHECKING` imports is the pattern ADR 0020 already uses.
- **Lazy exports in bakelib's subpackages** (`bakelib.spaces`, `bakelib.bakebooks.environ`): not done. The top-level package is where a `bakefile.py` imports from, and that alone gives the saving.

## Consequences

- A new public name goes in three places: the table, the `TYPE_CHECKING` block and `__all__`. A unit test fails when they disagree or a name does not resolve, and an integration test imports each name first in a fresh interpreter.
- `from bakelib import *` loads every Space, as before.
- `bakelib.params` and `bakelib.suppress` are submodules (`bakelib._params`, `bakelib.utils.suppress`), so the table keeps them apart from names defined in a module.
