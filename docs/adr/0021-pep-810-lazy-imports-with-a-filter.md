---
status: proposed
---

# PEP 810 lazy imports with a filter on 3.15+ targets

This amends [ADR 0018](0018-launcher-outside-the-bake-package.md), whose first rejected option named PEP 810 lazy imports for `bake/__init__.py`. On a 3.15+ target Python, the re-invoked process turns on lazy imports for every top-level import made by bake's own packages (`bake`, `bakelib`, `_bake_launcher`), its known dependencies and the standard library, through `sys.set_lazy_imports("all")` and `sys.set_lazy_imports_filter`. Imports made by the user's `bakefile.py`, its sibling modules and any other package stay eager. In ticket 05 of the lean startup spec (Python 3.15.2, 2026-12-06, 40 paired rounds under load 55 to 120), this cut `bake hello` from 478 to 293 modules and 94ms of child CPU (30%, 95% interval 86 to 98ms), and a bakelib `bake hello` from 573 to 338 modules and 140ms (33%, 132 to 145ms), with output identical to eager imports in 30 cases and all 47 startup e2e cells passing with the mode forced in every Python process. Lazy imports for everything (`-X lazy_imports=all`) saved at most 9ms more and changed what a `bakefile.py` does, so the filter is the line: deferring is safe for code we ship and test, not for code we do not see. ADR 0018's objection was side effects moving to first use; under the filter the user's imports keep their timing, and bake's own deferred side effects (loguru setup, settings reading env, [ADR 0020](0020-lazy-export-for-logging-only.md)) showed no change. Nothing changes on 3.11 to 3.14.

## Considered Options

- **Lazy imports for everything** (`-X lazy_imports=all` or `PYTHON_LAZY_IMPORTS=all`): rejected. It defers the user's `bakefile.py` imports, and ticket 05 found four changes: a sibling module imported by `bakefile.py` fails with `ModuleNotFoundError` at first use because bake takes the folder off `sys.path` after load; commands a sibling module registers at import are missing ("No such command"); import-time side effects in such a module never run; a missing dependency no longer fails the load, so bake's automatic `uv sync` never runs and the e2e cells for a lock behind `pyproject.toml` and a venv missing a dependency fail.
- **A filter limited to bake's packages and known dependencies, stdlib eager**: rejected. Same behaviour, but 25 to 30ms less saved than with the standard library included (331 against 293 modules on `bake hello`).
- **Do nothing on 3.15 and rely on hand-written lazy imports**: rejected as the only tool. Hand-written cuts stay the main tool because they help 3.11 to 3.14, but they cannot reach imports inside dependencies (typer, rich, pydantic), where most of the saving is.

## Consequences

- The re-invocation command gains a stdlib-only bootstrap that sets the mode and filter and then runs `bake.cli.bake` or `bake.cli.bakefile` as `__main__`. It must still work against an older bakefile in the target and leave the pre-run and healing probes (`-I -c "import ..."`) eager, so a broken environment is still caught before a task runs.
- The filter's list of known dependencies lives in `_bake_launcher` and needs a new entry when bake gains a dependency; a package missing from it stays eager, which is slower but safe.
- An import error inside bake or a known dependency can now surface at first use instead of at load. The e2e matrix runs with the mode forced on and off to keep this covered.
