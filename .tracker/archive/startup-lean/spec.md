# Lean startup for `bake` and `bakefile`

Status: ready-for-agent

Follow-up to [../startup/spec.md](../startup/spec.md). Reshaped on 2026-12-06 after two reviews of the first draft. The second review measured on Python 3.15.2 (deterministic module counts, paired median child CPU with 95% intervals) and is the evidence behind this version; see [notes.md](notes.md). Respects [ADR 0018](../../../docs/adr/0018-launcher-outside-the-bake-package.md) (launcher outside the `bake` package), [ADR 0019](../../../docs/adr/0019-bakebook-stays-on-basesettings.md) (`Bakebook` stays on `BaseSettings`) and [ADR 0020](../../../docs/adr/0020-lazy-export-for-logging-only.md) (lazy export for logging only), which this spec amends and does not supersede.

## Problem Statement

After the startup spec, every `bake` run is 40 to 53% faster, but each run still does work it does not need:

- Every `bake` and `bakefile` run reads dist metadata for `bake.__version__` (and bakelib's version) at import time, which loads 24 modules (about 12ms) that only `--version` and `which` use.
- Every run with a bakelib `bakefile.py` loads `urllib.request` and `http.client` (22 modules, 10 to 18ms) for a gitignore fetch and a file-URL helper that most tasks never call.
- Loading a bakelib `bakefile.py` loads every Space and Bakebook, though a bakefile uses a few (22 to 38ms).
- The launcher imports `logging` on every run though it logs only with `-v` (about 5ms, paired).
- `bakefile which` starts a full `bake` process in the target Python only to read a version string (about 0.88s per call).
- pydantic-settings imports `asyncio` at the top of its main module and uses it only for `async def` CLI commands (about 15ms on every run).
- Python 3.15's lazy imports (PEP 810) cut a `bake hello` from 480 to 304 modules and 27% of CPU in a first check, but nobody knows yet whether bake can use them safely.

## Solution

Make the process leaner without changing what the commands do, and keep it lean with the deterministic import-budget checks from the startup spec. No time targets: cuts are ranked by measured cost, and each lands with a blocklist entry that keeps it.

- `bake.__version__` and bakelib's version are read only when asked for.
- bakelib loads its network modules only in the code that fetches.
- The launcher loads `logging` only when it has something to log.
- `bakefile which` reads the target's bakefile version from dist metadata with the standard library, and falls back to today's probe.
- A time-boxed experiment decides whether bake turns on PEP 810 lazy imports for 3.15+ targets.
- After that decision, `bakelib` (not `bake`) may export its public names lazily, under a new ADR.
- The pydantic-settings `asyncio` fix is drafted upstream for the maintainer to send.

Users see the same commands, options, output and exit codes. Every change is a `perf`, `fix` or `test` commit; nothing here is breaking.

## User Stories

### Startup

1. As a bake user, I want `bake <command>` to start faster, so that small tasks do not feel sluggish.
2. As a bake user, I want a run that never prints a version to skip reading dist metadata, so that I do not pay for something I did not ask for.
3. As a bake user, I want `bake --version` and `bakefile --version` to print the same version as before, so that version checks keep working.
4. As a bake user, I want `bake.__version__` and `bakelib.__version__` to return the same value as before, so that code reading them keeps working.
5. As a bake user, I want `from bake import __version__` and `from bakelib import __version__` to keep working, so that my imports need no change.
6. As a bake user with a bakelib `bakefile.py`, I want a run that fetches nothing to skip loading network modules, so that every task in a downstream repo starts faster.
7. As a bake user whose task syncs a gitignore from GitHub, I want the fetch to behave exactly as before, including its errors, so that the speed-up costs me nothing.
8. As a bake user with managed content that points at a local file URL, I want the path resolved as before, so that the speed-up costs me nothing.
9. As a bake user running without `-v`, I want the launcher to skip loading `logging`, so that the first process is as small as it can be.
10. As a bake user running `bake -v`, I want the launcher's debug output unchanged, so that I can still diagnose startup.
11. As a bake user on Python 3.11 to 3.14, I want every hand-written cut to help me as much as on 3.15, so that I am not penalised for my project's Python.
12. As a bake user, I want every option, command name, output line and exit code unchanged, so that scripts and habits keep working.

### `bakefile which`

13. As a bakefile user, I want `bakefile which` to answer in well under a second, so that diagnosing my setup is not slow.
14. As a bakefile user, I want `bakefile which` to keep showing the target Python's path, bakefile version and Python version, so that the diagnosis is as useful as before.
15. As a bakefile user whose target environment has no bakefile metadata, I want `bakefile which` to fall back to today's probe, so that I still get an answer or "unable to query".

### PEP 810 experiment

16. As a bakefile maintainer, I want a time-boxed measurement of PEP 810 lazy imports on 3.15+ targets, so that I decide on data rather than a single check.
17. As a bakefile maintainer, I want the experiment to show whether any import side effect in bake, its dependencies or a typical `bakefile.py` changes behaviour when deferred, so that I know the risk before enabling it.
18. As a bakefile maintainer, I want the experiment to compare lazy imports for everything against a filter limited to bake's packages and known dependencies, so that I can choose the safer option if it is nearly as fast.
19. As a bakefile maintainer, I want the experiment to end with a recommendation (adopt, adopt with a filter, or drop) and an ADR draft if it recommends adopting, so that the decision is recorded.
20. As a bake user on Python 3.11 to 3.14, I want nothing to change for me from the experiment, so that its risk stays on 3.15+.

### Lazy exports in bakelib

21. As a bake user with a bakelib `bakefile.py`, I want bakelib to load only the Spaces and Bakebooks my bakefile uses, so that every run starts faster.
22. As a bake user, I want `from bakelib import X` to keep working for every public name with the same objects, so that downstream repos need no change.
23. As a bake user, I want `import bakelib; bakelib.X`, `from bakelib import *` and `dir(bakelib)` to keep working, so that attribute access, star imports and discovery behave as before.
24. As a bake user, I want my editor and type checker to resolve every public name of bakelib, so that completion, go-to-definition and type checking work as before.
25. As a bake user, I want an error from an optional part of bakelib to surface when I use that part, with the same exception type and message, so that lazy loading hides nothing.
26. As a bake user, I want any public bakelib name to import correctly whichever name I import first, so that import order never breaks my bakefile.
27. As a bakefile maintainer, I want a test that fails when bakelib's lazy-export table, its type-checking imports and its public names list disagree, or when a listed name does not resolve, so that a new public name cannot be half-added.
28. As a bakefile maintainer, I want an ADR saying why bakelib exports lazily and `bake` does not, so that a future reader does not repeat the `bake` attempt.

### Upstream

29. As a bakefile maintainer, I want an issue and a minimal PR for pydantic-settings' eager `asyncio` import drafted for my review, so that I can send them when I choose.
30. As a bake user, I want bake to pick up the pydantic-settings fix once it is released, with a blocklist entry for `asyncio`, so that the gain is kept.

### Measurement

31. As a bakefile maintainer, I want each ticket to record its before and after module counts and paired timing in its comments, so that each cut's gain is recorded without a separate report.

## Implementation Decisions

### Vocabulary

Uses the glossary terms **target Python**, **re-invocation**, **re-invoked process**, **bakelib**, **Bakebook** and **Space**. The process the user started is "the first process". "Lazy export" names a public package name that loads on first access (as ADR 0020 does for the logging names); "lazy import" names an import moved into the function that uses it.

### Order

Tickets in [issues/](issues/), in the order below. Each ticket is one commit, and each records its before and after numbers in its comments.

1. Lazy version reads in `bake` and `bakelib`, amending ADR 0020.
2. bakelib's network modules loaded only where used.
3. The launcher loads `logging` only with `-v`.
4. `bakefile which` reads the version from metadata.
5. PEP 810 experiment for 3.15+ targets, time-boxed.
6. Lazy exports in `bakelib`, with a new ADR. Blocked by 5.
7. pydantic-settings `asyncio` drafted upstream.

1 to 4 and 7 can start at once.

### Lazy version reads (ticket 1)

- `__version__` in `bake` and `bakelib` becomes a lazy export: it is read from dist metadata on first access and cached in the package namespace. It stays in `__all__` and in the `TYPE_CHECKING` block, so type checkers and star imports see it.
- `bake` reuses the module `__getattr__` that ADR 0020 added for the logging names. bakelib gets its own `__getattr__` for this one name.
- ADR 0020 is amended to add `__version__` to its exception list, with the measured saving. It stays the only lazy export in `bake`; every other public name stays eager.
- Measured (second review): `bake hello` loads 456 modules instead of 480, saving about 12ms (95% interval 6 to 18ms). Full lazy exports of every `bake` name reached 455 and were no faster in 100 rounds, because the CLI modules import nearly all of `bake` anyway. This is why the first draft's lazy exports in `bake` are dropped.

### Network modules in bakelib (ticket 2)

- `urllib.request`, `urllib.error` and `http.client` move from module level into the functions that fetch a gitignore template or turn a file URL into a path. `urllib.parse` is cheap and may stay.
- Behaviour, errors and exception types are unchanged.
- Measured: 22 modules on every bakelib run, 10 to 18ms.
- Recounted on the merged branch (2026-12-07, a bakelib `bake --help`): this cut alone removes 6 modules (`_scproxy`, `http`, `http.client`, `urllib.error`, `urllib.request`, `urllib.response`). With ticket 1, which drops the `email.*` modules dist metadata pulled in, the network and email modules loaded go from 35 to 10; the rest (`socket`, `ssl`, `selectors`, `base64`, `email`, `urllib.parse`) still load through other imports.

### Launcher without `logging` (ticket 3)

- The launcher imports `logging` only when the verbosity asks for log output. With no `-v` it loads no logging module, and `-v` debug output stays the same. The launcher stays stdlib-only (ADR 0018).
- Measured: about 5ms paired, on every run.

### `bakefile which` (ticket 4)

- The target probe runs the target Python in isolated mode with a stdlib snippet that prints the `bakefile` dist version from `importlib.metadata` and the Python version, and builds the same version line as today.
- What the line means: bakefile is installed in the target Python at that version. It no longer proves the CLI starts; a broken environment is still caught when a real run fails.
- When the metadata lookup fails (no dist, an error), it falls back to today's `-m bake.cli.bake --version` probe, so "unable to query" still appears when both fail.
- Measured: about 0.88s saved per call. It is rare, but the saving is large.

### PEP 810 experiment (ticket 5)

- Time-boxed to one working session. The output is a recommendation with evidence, not shipped behaviour.
- Applies only to 3.15+ target Pythons, through the re-invocation (`-X lazy_imports` or `sys.set_lazy_imports_filter`). Nothing changes on 3.11 to 3.14.
- Compares three modes on the startup e2e matrix and `bake bench-startup`: off, all, and a filter limited to bake's packages and known dependencies. Records module counts, paired timing and every behaviour difference.
- Looks specifically for deferred side effects: loguru setup (ADR 0020), settings reading the environment, import-time registration in the user's `bakefile.py`, and errors that move from import to first use.
- First check (second review, 8 cases): identical output, 304 modules instead of 480, 62 to 89ms less CPU (27%). Wider safety is unverified.
- If it recommends adopting, it drafts an ADR. Shipping is a separate ticket after the maintainer decides.

### Lazy exports in bakelib (ticket 6)

- The top-level `bakelib` package exports every public name lazily through a module-level `__getattr__` (PEP 562): a table maps each public name to its defining module, and the value is cached in the package namespace on first access.
- A `TYPE_CHECKING` block keeps one real import per public name (the pattern ADR 0020 uses), `__all__` stays, and `__dir__` returns the public names. Hand-written, with no `lazy_loader` dependency and no `.pyi` stub.
- `bake` stays eager apart from ADR 0020's names. The second review showed lazy exports in `bake` save one module and break 7 of 46 public names and 8 submodules on import cycles when imported first. bakelib passed all 154 import-first cases.
- A new ADR records lazy exports for bakelib only and why `bake` is different. It amends ADR 0018's first rejected option for bakelib, and leaves it standing for `bake`.
- Blocked by ticket 5: if PEP 810 is adopted for 3.15+, this ticket still helps 3.11 to 3.14, but its scope and the ADR wording depend on that decision.
- Measured: 22 to 38ms on bakelib runs.

### Upstream (ticket 7)

- pydantic-settings imports `asyncio` at the top of its main module and uses it only to run `async def` CLI commands. The ticket drafts an issue with paired measurements of a plain `import pydantic_settings`, and a minimal PR moving the import into that branch with a test that the import does not load `asyncio`. The PR goes to the maintainer's fork first; opening anything upstream is the maintainer's call.
- The gain (about 15ms on every run, paired) arrives only after an upstream release. When it lands, bake raises its pydantic-settings floor and adds `asyncio` to the blocklists in a follow-up commit.

### Compatibility contracts

- Public names of `bake` and `bakelib` stay importable from the same places, with the same objects.
- The re-invocation contract, command names and the meaning of `_BAKE_REINVOKED` are unchanged from the startup spec.
- No dependency changes; Track B of the first draft moved to [../backlog/lean-dependencies.md](../../backlog/lean-dependencies.md).

## Testing Decisions

- Good tests assert what a user sees or what is deterministic about a run: exit code, output, which modules were loaded, which processes started. They never assert wall time or which internal function ran.
- Seam 1 (existing): the real command as a subprocess with the startup trace on, as in the startup integration tests. Each cut adds a blocklist entry in the same commit:
    - dist metadata (`importlib.metadata`'s adapters) not loaded by a `bake hello` or `bake --help` that never reads the version;
    - `urllib.request` and `http.client` not loaded by a bakelib `bake --help`;
    - `logging` not loaded by the launcher's first process without `-v`;
    - `bakefile which` starting no `bake.cli` process when bakefile metadata is present;
    - bakelib Spaces the fixture's `bakefile.py` does not use not loaded (ticket 6).
- Seam 2 (existing): unit tests in process.
    - `bakefile which`: the metadata probe, the fallback, and both failing.
    - `__version__` resolves and equals the dist version for both packages.
    - bakelib's lazy-export consistency test: table, `TYPE_CHECKING` imports and `__all__` name the same set; every name resolves through `getattr`; `dir()` lists them; each public name imports first in a fresh interpreter.
    - gitignore fetch and file-URL errors unchanged.
- The import-first check for ticket 6 is a subprocess per name, since it needs a fresh interpreter.
- Prior art: the startup integration tests' import budgets and trace reader; `tests/unit/bake/ui/logger/test_deferred_setup.py` for lazy logging exports; the existing `which` and launcher output tests; typer's rich-not-imported test; CPython `test_site.StartupImportTests`.

## Out of Scope

- Lazy exports for every public name of `bake` (dropped: one module saved, import cycles).
- The stale catch for a 3.15 floor (ruff TID254, `require-lazy`, PLC0415 markers, a guard test): `requires-python` stays at 3.11 for years. Revisit when the floor moves.
- A sweep of the remaining eager imports on the `bake` and `bakefile` command paths: dropped as a ticket. Cuts with measured cost can come as their own small tickets.
- Dependency changes (ruff and ty to `[lint]`, filelock to `[lib]`, a dependency guard test): moved to [../backlog/lean-dependencies.md](../../backlog/lean-dependencies.md) for their own spec.
- A separate before/after report: each ticket records its own numbers.
- Shipping PEP 810 lazy imports: ticket 5 only recommends.
- Time targets or wall-time gating in CI.
- Building typer commands lazily, a target-Python cache, a Rust launcher, a warm bake server.
- Dropping pydantic_settings from `Bakebook` (ADR 0019).
- Sending anything upstream without the maintainer's go.

## Further Notes

- Measured by the second review on Python 3.15.2, in scratch copies, paired median child CPU with 95% intervals: lazy `__version__` 12ms (6 to 18), 24 modules; bakelib network modules 10 to 18ms, 22 modules; bakelib lazy exports 22 to 38ms; launcher `logging` 5ms; `bakefile which` 0.88s wall; pydantic-settings `asyncio` 15ms; PEP 810 all 62 to 89ms (27%), 304 modules instead of 480.
- The first draft's figures came from single loaded `-X importtime` rounds and overstate several costs (`logging` 13ms is 5ms paired; `asyncio` 36 to 41ms is 15ms). Use paired runs for every before and after.
- `requires-python` is `>=3.11`, so the `lazy import` syntax cannot be used in the source yet.
