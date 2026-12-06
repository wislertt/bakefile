# 06: Lazy exports in `bakelib`, with an ADR

Status: ready-for-agent
Blocked by: 05

Spec: [../spec.md](../spec.md), "Lazy exports in bakelib".

## What to build

Every public name of the top-level `bakelib` package loads on first access through a module-level `__getattr__` (PEP 562): a table maps each name to its defining module, and the value is cached after the first access. A `TYPE_CHECKING` block keeps one real import per public name, `__all__` stays, and `__dir__` returns the public names. A bakelib `bakefile.py` then loads only the Spaces and Bakebooks it uses. `bake` stays eager apart from ADR 0020's names. A new ADR records lazy exports for bakelib only, why `bake` is different (one module saved, import cycles), and amends ADR 0018's first rejected option for bakelib. Scope and ADR wording follow ticket 05's recommendation.

## Acceptance criteria

- [ ] `from bakelib import X`, `bakelib.X`, `from bakelib import *` and `dir(bakelib)` work for every public name with the same objects.
- [ ] Consistency test: the table, the `TYPE_CHECKING` imports and `__all__` name the same set, and every name resolves.
- [ ] Import-first test: each public name imports correctly first in a fresh interpreter.
- [ ] Blocklist entry in this commit: Spaces the fixture's `bakefile.py` does not use are not loaded.
- [ ] Missing-optional-dependency errors unchanged; this repo's `bakefile.py` and the fixtures run unchanged; ty passes.
- [ ] ADR written and linked from ADR 0018.
- [ ] Module counts and a paired timing for a bakelib `bake hello` before and after recorded in the comments (review measured 22 to 38ms).

## Comments
