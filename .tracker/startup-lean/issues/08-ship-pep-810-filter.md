# 08: Ship PEP 810 lazy imports with a filter for 3.15+ targets

Status: ready-for-agent
Blocked by: None (05 resolved; the maintainer approved the direction on 2026-12-07, and [ADR 0021](../../../docs/adr/0021-pep-810-lazy-imports-with-a-filter.md) is set to accepted when this lands)

Spec: [../spec.md](../spec.md), "PEP 810 experiment". Evidence: ticket 05's comments.

## What to build

On a 3.15+ target Python, the re-invoked process runs with lazy imports on for imports made by `bake`, `bakelib`, `_bake_launcher`, bake's known dependencies and the standard library, and eager for everything else (the user's `bakefile.py`, its sibling modules, other packages). The launcher passes a stdlib-only bootstrap (for example `-P -c <code>`) that calls `sys.set_lazy_imports_filter` and `sys.set_lazy_imports("all")` when `sys` has them, then runs `bake.cli.bake` or `bake.cli.bakefile` as `__main__` with `runpy`, so it is a no-op on 3.11 to 3.14 and works against an older bakefile in the target. The allowlist and the bootstrap live in `_bake_launcher` (ADR 0018: stdlib only). The `-I` probes (`can_import`, `can_find_package`) stay eager. Decide in the ticket whether the in-process path (no re-invocation) also sets the filter before it imports `bake`; ticket 05 measured only the re-invoked process.

## Acceptance criteria

- [ ] On 3.15+, a `bake hello` re-invoked process loads about 293 modules (ticket 05), checked by a module budget in the startup integration tests; on 3.11 to 3.14 nothing changes.
- [ ] A user's `bakefile.py` stays eager: a sibling module import used only in a task, a sibling module that registers commands at import, and a missing dependency that triggers the automatic `uv sync` all behave as today (tests).
- [ ] The startup e2e matrix passes with the filter on, and with it forced off.
- [ ] An old target bakefile (version pairs) still runs from a new launcher.
- [ ] A test fails when a base dependency of `bakefile` is missing from the allowlist.
- [ ] ADR 0021 set to accepted and linked from ADR 0018.
- [ ] Paired timing before and after recorded in the comments.
- [ ] Cleanup reminder for when 3.15 becomes the floor: the bootstrap gates on `sys.version_info >= (3, 15)` (not `hasattr`), so ruff's UP036 flags it once `requires-python` reaches 3.15. Hand-written laziness the filter makes redundant (imports moved into functions for startup, bakelib's `_EXPORTS` table, ADR 0020's `__getattr__`) carries one marker comment, and a unit test fails listing every marked place when `requires-python`'s floor is 3.15 or higher.

## Comments

- 2026-12-07: The maintainer approved this as a follow-up after the startup-lean branch lands, on its own branch. Added the cleanup reminder criterion at the maintainer's request.
