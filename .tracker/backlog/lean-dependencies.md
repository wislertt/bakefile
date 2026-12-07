# Lean dependencies: filelock to `[lib]`, ruff and ty through `uvx`

Status: resolved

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

## Comments

2026-12-07, implementation:

- Spike, ty resolution: `uvx ty@1.2.0 check` in a standalone copy of `examples/python-package` (no parent `pyproject.toml`, `VIRTUAL_ENV` unset) found `.venv` on its own and resolved `rich`, `pytest` and `bakelib`. It does not in two cases: an inherited `VIRTUAL_ENV` wins over `.venv`, and in the in-repo example ty picks the repo root as its project (the nearest `pyproject.toml` with `[tool.ty]`), finds no `.venv` there, and falls back to the uvx tool environment's interpreter on `PATH`, so `python_package` does not resolve. `--project .` did not change that. `--python .venv` resolved every case, so the uvx fallback always passes it.
- Spike, overhead on a warm cache (median of 20, `--version`): direct ruff 13 ms, `uvx ruff@0.17.6` 44 ms, `uv tool run ruff@0.17.6` 33 ms, direct ty 15 ms, `uvx ty@1.2.0` 50 ms, `uv run ruff` 40 ms. So about 30 ms per call, the same as the `uv run` it replaces.
- Built as decided, with these choices: the command is `uv tool run` (the same as `uvx`) so `bakefile lint` can use the uv binary bake ships (`find_uv_bin`), and `PythonSpace` uses the same spelling. "Installed in the project env" means the tool's executable is in `.venv/bin` (`Scripts` on Windows); otherwise `uv run` keeps today's behaviour. The pins are `TOOL_PINS` in `src/bake/manage/tool_pins.py`. ruff and ty are in the dev group with floors at the current versions.
- The dependency channel test needs one allowlist entry, and not the one expected: bake imports `uv` (`find_uv_bin`), but nothing in bake or the launcher imports `dotenv`; bake needs python-dotenv only through pydantic-settings' `env_file`. It stays in the base, listed in `NOT_IMPORTED` with that reason. Moving it to `[lib]` would save nothing, since pydantic-settings requires it.
- Other risks: the guard now also checks every exact `[locked]` pin that is not a base dependency against `uv.lock` (before, a stale transitive pin passed). `bakefile lint`'s ruff and ty have one call site, `src/bake/manage/lint.py`; bakelib's `pep723-bakefile-lint` step shells out to `bakefile lint`, so it follows.
- No changelog file in the repo (releases are on GitHub), so the note is the `BREAKING CHANGE:` footer of the `feat!` commit.
- Open: the uvx fallback needs `.venv` to exist; with no `.venv`, ty errors instead of `uv run` creating the environment. `setup-dev` creates it, so this only bites a lint before setup. `UV_PROJECT_ENVIRONMENT` is not honoured (the Space already assumes `.venv` elsewhere).
