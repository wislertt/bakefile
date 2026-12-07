# Lean dependencies: filelock to `[lib]`, ruff and ty through `uvx`

Status: ready-for-agent

Moved out of [../archive/startup-lean/spec.md](../archive/startup-lean/spec.md) (its Track B, tickets 02 and 03 of the first draft) on 2026-12-06. It is not a startup change, and it is a breaking release that amends [ADR 0002](../../docs/adr/0002-two-dependency-channels.md) and the "Locked extra" glossary entry. Direction agreed on 2026-12-07 (below); small enough for one ticket, not a spec.

## Problem

- Every inline (PEP 723) `bakefile.py` gets its own script environment, about 0.15GB with `bakefile[lib]`, and each installs the ruff (22MB) and ty (30MB) binaries. The real disk and sync saving is unmeasured.
- In a project-level setup, bakefile's floors for ruff and ty constrain the user's own project.
- filelock is a base dependency although only bakelib's machine lock imports it (`src/bakelib/spaces/base/machine_lock.py`). It went into the base by mistake in the 0.0.95 commit `32a306f4`, and nothing stops the next such mistake. `uv.lock` shows no other package that pulls in filelock, so moving it is a real saving.

## Decided direction

### filelock to `[lib]`

Move it from `dependencies` (and its exact pin from `[locked]`) to `[lib]`.

### Dependency channel test

An AST test that catches a dependency in the wrong channel:

- Collect every import (including in-function imports) under `src/bake` and `src/_bake_launcher`, and separately under `src/bakelib`.
- Map top-level modules to distributions with `importlib.metadata.packages_distributions()` (`yaml` to `pyyaml`, `dotenv` to `python-dotenv`).
- Assert each base dependency is imported by `bake` or the launcher, apart from a short allowlist of binary-only dependencies (`uv`).
- Assert each `[lib]` dependency is imported only from `bakelib`.

It checks what we declare, not what gets installed transitively. Today it fails on filelock.

### ruff and ty leave the base, run through `uvx`

No `[lint]` extra. uv is already a base dependency.

- `bakefile lint` (`src/bake/manage/lint.py`, today `find_ruff_bin()` from bake's environment) runs `uvx ruff@<pin>` and `uvx ty@<pin>`. It lints `bakefile.py`, so bake's version is the right one.
- `PythonSpace` lint steps (`src/bakelib/spaces/python/space.py`, today `uv run ruff` and `uv run ty`) use the project environment's ruff and ty when installed there, so the project's lockfile stays the authority. Otherwise they fall back to `uvx` with bake's pin.

### Pins follow `uv.lock`

- ruff and ty stay in the dev dependency group, so Renovate keeps bumping them in `uv.lock`.
- A shipped constant (for example `TOOL_PINS = {"ruff": ..., "ty": ...}` under `src/bake/manage/`) holds the exact versions.
- The `locked-pins-update` step of `bake update` (`bakefile.py`, through `scripts/locked_pins.py`) rewrites that constant from `uv.lock`.
- `guard_invariants` fails when the constant drifts from `uv.lock`, so a Renovate bump fails CI until someone runs `bake update`.

### Release

One `!` release with a changelog note: projects that relied on bakefile for ruff and ty get them through `uvx` unless they declare their own. Amend ADR 0002 and the "Locked extra" glossary entry.

## To verify first

- ty under `uvx` resolves the project's third-party imports: it should find `.venv` in the project root, or needs `--python .venv`. Check on the example project before building the rest.
- `uvx` overhead per call on a warm cache (expected tens of milliseconds, unmeasured).
- First run needs index access to fill uv's tool cache (same class as `uv sync`, but new for `bakefile lint`).

## Other risks from the first-draft review

- `scripts/locked_pins.py` reads only `project.dependencies` when relaxing and guarding. With filelock in `[lib]` and ruff and ty out of the base, check that the guard still covers every exact pin and rejects a stale one.
- `bakefile lint` itself runs through bakelib's lint code (`src/bakelib/spaces/base/_lint.py`), so the tool lookup has more than one call site.
