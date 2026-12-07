# Lean startup and dependencies: decision notes

Status: kept as the evidence behind [spec.md](spec.md); where the two differ, the spec wins. From a grilling session on 2026-12-06, after the startup spec's tickets 01 to 13 landed on `startup`.

## Reshape after review (2026-12-06)

Two reviews of the first draft followed. The second measured on Python 3.15.2 in scratch copies (deterministic module counts, paired median child CPU with 95% intervals) and the spec now follows it. Most of the sections below describe the first draft and are kept as history.

- **Lazy exports in `bake` dropped.** The CLI modules already import nearly all of `bake`: `bake hello` loads 480 modules today, 456 with a lazy `__version__` alone, 455 with every name lazy, and full lazy exports were no faster in 100 rounds. Under full lazy exports, 7 of 46 public names and 8 submodules fail on import cycles when imported first. ADR 0020 is amended (adds `__version__`), not superseded.
- **Lazy exports in bakelib kept**, under their own ADR: 22 to 38ms, all 154 import-first cases pass. Waits for the PEP 810 decision.
- **New cuts found:** `urllib.request` and `http.client` at the top of two bakelib modules (22 modules, 10 to 18ms on every bakelib run).
- **PEP 810 promoted** from parked to a time-boxed experiment: `-X lazy_imports=all` gave identical output in 8 checks, 304 modules instead of 480, 62 to 89ms less CPU (27%). Wider safety unverified.
- **Dropped:** the stale catch (guards a 3.15 floor years away), the eager-import sweeps (targets came from noisy single rounds), the separate before/after report (each ticket records its own numbers).
- **Track B moved** to [../backlog/lean-dependencies.md](../../backlog/lean-dependencies.md): it also breaks `PythonSpace`'s `uv run ruff` and `uv run ty` where the project gets them only through bakefile, and `scripts/locked_pins.py` relaxes only base dependencies.
- **Corrected figures:** `logging` 13ms is 5ms paired; pydantic-settings `asyncio` 36 to 41ms is 15ms. The dist-metadata loader is `pydantic.plugin._loader` pulling `importlib.metadata`; `email` is already loaded by then.
- **Order by payoff on the daily path:** lazy `__version__`, bakelib network modules, launcher `logging`, `bakefile which`, PEP 810 experiment, bakelib lazy exports, upstream `asyncio`.

## Decisions and why

- **No time targets.** The goal is a lean process: cut what a run does not use. Cuts are ranked from `-X importtime` data; small cuts are fine when cheap and covered by the stale catch. The ticket 13 report's "proposed target" and "keep below" columns stay a reference only. Regressions are caught by the deterministic import-budget blocklists, not wall time.
- **Main scenario order**: `bake <task>` with a bakelib `bakefile.py` (the daily path in company repos), then the plain `bakefile` commands, then `--help` (mostly typer's rendering).
- **pydantic, typer, rich are the fixed floor.** ADR 0019 keeps `BaseSettings`; the Typer app needs typer and rich. Only what sits beside them is cut.
- **Hand-written lazy imports are the main tool**, because only they help 3.11 to 3.14. PEP 810 helps 3.15+ targets only.
- **Lazy exports for all public names** of `bake` and `bakelib` (PEP 562), so `from bake import X` stays the user-facing API. Reopens ADR 0018's first rejected option and supersedes ADR 0020 (which landed during the session and said "every other public name stays eager"). ADR 0018's objections are answered: side effects (loguru setup) are already deferred by ADR 0020; type checkers get a `TYPE_CHECKING` block.
- **Stale catch**: ruff TID254 with `require-lazy`, PLC0415 with `# noqa` markers, and one guard test for what ruff cannot see (function-level imports and lazy-export tables). `pyproject.toml`'s `require-lazy` is the single list; the blocklists read it.
- **`bakefile which`**: "installed at version X" is enough for a diagnostic; a broken env is caught when a real run fails. Fallback to the import probe keeps "unable to query".
- **Dependencies are a separate concern from startup time**: an installed but unimported dependency costs nothing at startup. They cost install footprint (each inline `bakefile.py` has its own script env, about 0.15GB with `bakefile[lib]`) and version constraints in the user's project.
- **ruff and ty to `[lint]`** (breaking is acceptable), `[locked]` keeps pinning them. **filelock to `[lib]`**: it went into the base in the 0.0.95 commit (`32a306f4`) by mistake; it is the only bakelib-only base dependency (checked every one: orjson, pyyaml, python-dotenv are also used by `bake` itself).
- **uv stays**: the launcher runs `uv python find` on every run and finds the binary through the uv package; it also syncs and heals script envs.
- **One `!` release** for Track B, so users hit the break once.

## Rejected or parked options

- `__lazy_modules__` replacing hand-written lazy imports: rejected, no gain on 3.11 to 3.14.
- `-X lazy_imports=all` (or a filter) from the launcher for 3.15+ targets: parked as a later experiment; it changes when import side effects run, including in the user's `bakefile.py`, so only with a filter limited to our packages and known dependencies, and only if it saves 50ms or more with the e2e matrix passing forced on and off.
- `lazy_loader` (SPEC 1) or a `.pyi` stub for lazy exports: rejected, a dependency or a second file to keep in sync; the inline `TYPE_CHECKING` block follows the pattern `bake` already used for `logger`.
- `bakefile lint` running ruff and ty through `uv tool run`: rejected, needs network on first use and bake picks the version, not the project.
- Lazy typer commands (candidate 4): out of scope until data shows app building matters.
- Target-Python cache: rejected earlier (about 20ms, stale-path risk); `--cache-poc` was removed from the bench tool.

## Industry pattern for lazy package exports (from memory, not checked against sources)

pandas imports eagerly (hence its slow import); numpy keeps its core eager and loads some submodules through `__getattr__`; scipy loads submodules lazily; SPEC 1 / `lazy_loader` (scikit-image, NetworkX, MNE) uses `__getattr__`, `__dir__`, `__all__` and a `.pyi` stub. PEP 562 (Python 3.7) is the mechanism; PEP 810 makes it syntax on 3.15.

## Verified facts (2026-12-06)

- Python 3.15.2: `sys` has `set_lazy_imports`, `set_lazy_imports_filter`, `lazy_modules`; `-X lazy_imports=all` accepted; `__lazy_modules__ = ["json"]` then `import json` leaves json out of `sys.modules` until first use.
- ruff 0.17.6, TID254 (stable, no preview): with `require-lazy = ["json"]`, `import json` at top level passes at `--target-version py311` and reports "`json` should be imported lazily" (unsafe fix to `lazy import`) at py315. It ignores imports inside functions; PLC0415 flags those on every version. Reproduce: a file with a top-level `import json` and a function-level `import yaml`, then `ruff check --isolated --target-version py3XX --select TID254,PLC0415 --config 'lint.flake8-tidy-imports.require-lazy=["json","yaml"]'`.
- `bakefile which` slowness: it runs `<target> -m bake.cli.bake --version`, a full `bake` import in the target Python.
- pydantic-settings 2.16.4: `import asyncio` at the top of its main module, used only in the CLI source's command runner for `async def` commands; the only top-level asyncio import in the package. Among typer, rich, pydantic, click and loguru, only loguru imports asyncio, and only in a module loaded on demand.
- typer's `rich_utils` imports `rich.markdown` at its top, but `rich_utils` itself loads only to render help or errors (since typer's lazy-load change), and bake uses `rich_markup_mode="rich"`.
- bakelib's lint steps run the project's own `uv run ty`; `bakefile lint` finds ruff through the environment it runs in (the ruff package's binary finder).
- Installed sizes in this repo's venv: ty 30MB, uv 27MB, ruff 22MB (binaries); pygments 5.3MB, pydantic_core 4.7MB, pydantic 3.3MB, rich 2.5MB, typer and click 2MB, filelock 1.0MB, pyyaml 0.9MB.

## Upstream acceptance evidence (checked 2026-12-06)

pydantic-settings (pydantic/pydantic-settings): likely to accept a minimal, measured PR.

- Outside contributors are merged regularly (several per month); first-time PRs that were closed were duplicates or already fixed, closed politely, not rejected. Issue first, then a linked PR, is the usual flow. No CONTRIBUTING file; an AI review bot comments on every PR.
- For: library code already uses function-local imports; a `TYPE_CHECKING` import move was merged ([pydantic/pydantic-settings#880](https://github.com/pydantic/pydantic-settings/pull/880)).
- Against: no import-time PR filed before; a test-only PR moved function-local imports to the top ([pydantic/pydantic-settings#927](https://github.com/pydantic/pydantic-settings/pull/927)); an open PR edits the same async block ([pydantic/pydantic-settings#1090](https://github.com/pydantic/pydantic-settings/pull/1090)), so expect a rebase.
- No existing issue or PR about import time or asyncio's cost.
- Follow-up after the asyncio PR: the cloud providers in `pydantic_settings.sources` (48 to 54ms, AWS provider alone 17ms).

typer (fastapi/typer): low odds, slow; Discussion first.

- The PR template asks to start with a GitHub Discussion and open a PR only when a team member asks.
- Merged: "Lazy-load `rich_utils` to reduce startup time" ([fastapi/typer#1128](https://github.com/fastapi/typer/pull/1128)), after about 7 months and an added test.
- Declined by the maintainer as not worth the risk: a small import-time cut ([fastapi/typer#1364](https://github.com/fastapi/typer/pull/1364)).
- Open: "Defer Typer imports on Python 3.15" (PEP 810, 31 files, [fastapi/typer#2028](https://github.com/fastapi/typer/pull/2028)); may cover `rich.markdown` on 3.15.
- Of the last 100 closed PRs: 37 merged from members, 13 from outside contributors, 25 first-time PRs closed unmerged.

## Rules carried from the session

- Upstream work is drafted only; the PR goes to the maintainer's fork first, and anything upstream (issue, PR, comment) waits for the maintainer's go. Written in the maintainer's plain voice, with no AI attribution and no reference to other issues or PRs.
- Ticket 07 stops for review if keeping pydantic_settings off the plain `bakefile` commands needs a design change.

## If `.tracker/startup/` is gone

Links to `../startup/` point at the startup spec's directory, which is deleted once all its tickets are resolved. The numbers this spec relies on are copied into the spec's Further Notes; the full ticket 13 report is in git history (commit `4309987d`, "add the startup before/after report").
