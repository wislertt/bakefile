# Lean dependencies: ruff and ty to `[lint]`, filelock to `[lib]`

Status: needs-triage

Moved out of [../archive/startup-lean/spec.md](../archive/startup-lean/spec.md) (its Track B, tickets 02 and 03 of the first draft) on 2026-12-06. Needs its own spec: it is a breaking release, and it amends [ADR 0002](../../docs/adr/0002-two-dependency-channels.md) and the "Locked extra" glossary entry.

## Problem

- Every inline (PEP 723) `bakefile.py` gets its own script environment, about 0.15GB with `bakefile[lib]`, and each installs the ruff (22MB) and ty (30MB) binaries that only `bakefile lint` uses. The real disk and sync saving is unmeasured.
- In a project-level setup, bakefile's floors for ruff and ty constrain the user's own project.
- filelock is a base dependency although only bakelib's machine lock uses it (it went into the base by mistake in the 0.0.95 commit `32a306f4`), and nothing stops the next such mistake.

## First-draft proposal

- A new `[lint]` extra holds ruff and ty; `[locked]` keeps exact pins for them. `bakefile lint` exits with a message naming `bakefile[lint]` when a tool is missing.
- filelock moves to `[lib]`.
- An AST test maps each base dependency to an import under `bake` or the launcher (or an allowed binary: uv), and each `[lib]` dependency to imports under bakelib only.
- One `!` release with a changelog note.

## Risks found in review (not yet verified by running)

- `PythonSpace` runs `uv run ruff` and `uv run ty` on every `bake lint`. A project that gets ruff and ty only through bakefile (the example project does) would break when they leave the base. The spec must decide how bakelib's lint steps find the tools.
- `scripts/locked_pins.py` relaxes only base dependencies; with the move, filelock, ruff and ty are no longer relaxed, and the guard accepts a stale pin such as `ruff==0.1.0`.
- `bakefile lint` itself runs through bakelib's lint code, so the missing-tool message has more than one call site.
