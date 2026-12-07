# Loose floors for libraries, exact pins in a `locked` extra

`[project.dependencies]` holds true minimum floors so library consumers keep resolver freedom. `[project.optional-dependencies.locked]` holds exact `==` pins for using bakefile as a CLI, the way `uvx` or `uv tool install` runs it (`uv tool install "bakefile[locked]"`), giving them a reproducible tested set. The alternative, one exact-pinned list, would break library consumers; one loose list would make tool installs drift.

Pins change only through `bake update`: it relaxes non-held pins to their floors, runs `uv lock --upgrade`, then re-pins from `uv.lock`. The order matters, because exact pins cap their own upgrade if they are left in place. Renovate is disabled for these entries, and a `# hold` comment exempts a pin. The invariants are enforced by `scripts/locked_pins.py` inside `bake lint --all-tiers`, which CI runs.

## Amendment, 2026-12-07: ruff and ty through `uv tool run`, filelock in `[lib]`

ruff and ty left both channels. Every inline `bakefile.py` gets its own script environment, so each copy installed the two binaries (about 50MB), and in a project-level setup bakefile's floors constrained the project's own ruff and ty. `bakefile lint` now runs them through `uv tool run` (`uvx`; uv is already a base dependency) at the exact versions in `bake.manage.tool_pins.TOOL_PINS`, and `PythonSpace`'s lint steps use the project environment's ruff and ty when installed there, so the project's lockfile stays the authority, and fall back to the same pins otherwise. A `[lint]` extra was rejected: it would bring the binaries back into every script environment that asks for linting.

The pins stay in the dev dependency group, so Renovate bumps them in `uv.lock` as usual. The `locked-pins-update` step of `bake update` rewrites `TOOL_PINS` from `uv.lock`, and the `locked-pins` lint step fails when they drift, so a bump fails CI until someone runs `bake update`. The same step now checks every exact `[locked]` pin against `uv.lock`, not only those of base dependencies.

filelock moved from the base to `[lib]`, since only bakelib's machine lock imports it. A unit test (`tests/unit/test_dependency_channels.py`) now reads the imports under `src/` and fails when a base dependency is not imported by bake or the launcher, or a `[lib]` dependency is imported outside bakelib.
