# 06: Lazy exports in `bakelib`, with an ADR

Status: resolved
Blocked by: 05

Spec: [../spec.md](../spec.md), "Lazy exports in bakelib".

## What to build

Every public name of the top-level `bakelib` package loads on first access through a module-level `__getattr__` (PEP 562): a table maps each name to its defining module, and the value is cached after the first access. A `TYPE_CHECKING` block keeps one real import per public name, `__all__` stays, and `__dir__` returns the public names. A bakelib `bakefile.py` then loads only the Spaces and Bakebooks it uses. `bake` stays eager apart from ADR 0020's names. A new ADR records lazy exports for bakelib only, why `bake` is different (one module saved, import cycles), and amends ADR 0018's first rejected option for bakelib. Scope and ADR wording follow ticket 05's recommendation.

## Acceptance criteria

- [x] `from bakelib import X`, `bakelib.X`, `from bakelib import *` and `dir(bakelib)` work for every public name with the same objects.
- [x] Consistency test: the table, the `TYPE_CHECKING` imports and `__all__` name the same set, and every name resolves.
- [x] Import-first test: each public name imports correctly first in a fresh interpreter.
- [x] Blocklist entry in this commit: Spaces the fixture's `bakefile.py` does not use are not loaded.
- [x] Missing-optional-dependency errors unchanged; this repo's `bakefile.py` and the fixtures run unchanged; ty passes.
- [x] ADR written and linked from ADR 0018.
- [x] Module counts and a paired timing for a bakelib `bake hello` before and after recorded in the comments (review measured 22 to 38ms).

## Comments

### 2026-12-06: lazy exports shipped

`src/bakelib/__init__.py` now imports nothing at module level: `_EXPORTS` maps each public name to its defining module (`_SUBMODULES` holds `params` and `suppress`, which are modules), `__getattr__` imports on first access and caches the value in the package namespace, and the eager imports moved under `TYPE_CHECKING`. `__all__` and `__dir__` are unchanged. ADR: [0022](../../../../docs/adr/0022-lazy-exports-in-bakelib.md), linked from ADR 0018's first rejected option.

**Tests.** `tests/unit/bakelib/test_init.py`: the table, the `TYPE_CHECKING` names (read from the source with `ast`) and `__all__` are one set; with the cache cleared, `bakelib.X`, `from bakelib import X` and `from bakelib import *` give the same object as the real import from the `TYPE_CHECKING` block, for every name; `dir()` lists every name before access; a part that fails to import (`bakelib.spaces.node` blocked) raises its `ModuleNotFoundError` on use while other names still load. `tests/integration/startup/test_bakelib_import_first.py`: each of the 66 names imported first in a fresh interpreter. Blocklist in `test_bakelib_import_budget.py`: the six-name fixture does not load `bakelib.bakebooks.environ`, `bakelib.bakebooks.meta`, `bakelib.spaces.dvc`, `bakelib.spaces.misc` or `bakelib.spaces.node` (red before the change). This repo's `bake --help` output is byte-identical before and after; `tests/unit/bakelib`, `tests/integration/startup`, `tests/integration/examples` and `tests/integration/fixtures/bakelib` pass; `bake lint` (ty included) passes. Missing optional dependencies (keyring, pathspec, tenacity, zerv) were already imported inside the functions that use them, so their errors are unchanged.

**Measured.** `bake hello` run in process (`VIRTUAL_ENV` set to the venv, so no re-invocation), old and new `bakelib` as two copies of the package put first on `PYTHONPATH`, so both read the same way and from their own bytecode cache. Lazy imports off: Python 3.14.10, and 3.15.2 with `sys.get_lazy_imports() == "normal"` (no filter, ticket 08 not shipped). 40 rounds, order shuffled per round; median of the paired differences with a bootstrap 95% interval. Machine load 17 to 33 (other agents' runs), so wall time is reported but too noisy to rank; CPU is user+sys of the child.

| `bakefile.py` imports                                | Python | modules (bakelib's)  | CPU before | CPU after | CPU saving      | wall saving       |
| ---------------------------------------------------- | ------ | -------------------- | ---------- | --------- | --------------- | ----------------- |
| `PythonLibSpace`                                     | 3.14   | 542 (79) to 502 (45) | 406ms      | 359ms     | 47ms (41 to 52) | 128ms (68 to 165) |
| `PythonLibSpace`                                     | 3.15   | 549 (79) to 508 (45) | 345ms      | 305ms     | 36ms (35 to 40) | 152ms (63 to 211) |
| six names (four Spaces, `CleanUtils`, `SecretUtils`) | 3.14   | 542 (79) to 519 (58) | 407ms      | 385ms     | 28ms (19 to 37) | 47ms (4 to 121)   |
| six names                                            | 3.15   | 549 (79) to 525 (58) | 333ms      | 312ms     | 23ms (20 to 26) | 17ms (-24 to 50)  |

The CPU savings match the review's 22 to 38ms. Scripts in `/tmp/t06probe/` (outside the repo).
