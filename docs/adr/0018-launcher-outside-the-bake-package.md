---
status: accepted
---

# The launcher lives outside the `bake` package

The entry points of `bake`, `bakefile` and `bf` point at a private top-level module, `_bake_launcher`, shipped in the same wheel as `bake` and `bakelib`. Any `bake.*` import runs `bake/__init__.py`, which loads pydantic_settings, typer, rich, loguru and every CLI module (about 0.4 to 0.6s), and the first process only needs to find the `bakefile.py`, choose the target Python and start the re-invoked process, which imports it all again. The launcher does that with the standard library only and imports `bake` only when it must: no re-invocation needed, something to print, an option it does not parse, `-vv` or more, or a failed run to heal. It owns the stdlib-only resolution code (finding `bakefile.py`, reading PEP 723 metadata, choosing the target Python), and `bake` imports it from there, so there is one copy. The re-invocation command (`<python> -P -m bake.cli.bake|bake.cli.bakefile` with `_BAKE_REINVOKED=1`) is unchanged, so old and new versions interoperate both ways. [ADR 0021](0021-pep-810-lazy-imports-with-a-filter.md) later runs the same CLI modules through a stdlib-only `-P -c` bootstrap that turns on PEP 810 lazy imports with a filter on 3.15+, keeping that interop.

## Considered Options

- **Lazy exports in `bake/__init__.py`** (module `__getattr__`, or PEP 810 lazy imports on Python 3.15): rejected. Import side effects (loguru setup, settings reading env) move to first use, and type checkers need extra `TYPE_CHECKING` imports for every public name. [ADR 0020](0020-lazy-export-for-logging-only.md) makes an exception for the logging names. [ADR 0021](0021-pep-810-lazy-imports-with-a-filter.md) adopts PEP 810 lazy imports on 3.15+, with a filter that keeps the user's own imports eager. [ADR 0022](0022-lazy-exports-in-bakelib.md) takes this option for `bakelib`, which has no import side effects.
- **A Rust launcher**: rejected. In the PoC it saved about 40ms more than the Python launcher, within run-to-run noise, while duplicating resolution, PEP 723 parsing, Python detection and healing in a second language and turning a pure-Python package into per-platform wheels.
- **Parsing options with typer in the launcher**: rejected for now. Typer costs about 30ms warm (239ms on a cold disk cache) against a launcher of about 55ms; a stdlib parser with a fallback to the full path, guarded by a parity test against bake's typer parse, keeps the fast path cheap without risking a wrong `bakefile.py`.
