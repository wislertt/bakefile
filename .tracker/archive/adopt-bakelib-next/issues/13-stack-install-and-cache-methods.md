# 13: Stack install and cache methods

**What to build:** Stack Spaces describe how to install and cache their dependencies through `BaseSpace` methods, and `setup-dev` installs through them, so local and CI installs share one source (spec: Shared CI workflows, user stories 46 to 48).

**Blocked by:** None (can start immediately)

**Status:** resolved

- [x] `BaseSpace` methods, extended with `super()`: install commands (ordered), CI cache paths, CI cache key files
- [x] `PythonSpace`, `BunSpace`, `NpmSpace` and `RustSpace` fill them (Python: `uv sync --all-extras --all-groups --frozen`, uv and ruff caches, `.venv`, `uv.lock`; Bun: `bun install --frozen-lockfile`, its cache, `node_modules`, `bun.lock` and `package.json`)
- [x] setup-dev runs the install commands instead of each Space's own install line
- [x] Dry-run tests: setup-dev for each stack and for Python plus Bun runs the commands in base order

## Comments

- Method names: `_get_install_commands()` (no `ci_` prefix, since setup-dev runs it too), `_get_ci_cache_paths()`, `_get_ci_cache_key_files()`. Install commands are a list in base order (`[*super(), own]`, the deepest base first, as `_setup_project()`'s `super()` chain ran them before); cache paths and key files are sets, so ticket 14 sorts them.
- `BaseSpace._setup_project()` runs the install commands last, after `pre-commit install` and `bakefile sync --frozen`; Spaces that extend `_setup_project()` (dvc, fnox) still run their steps after them.
- `RustSpace` has no install command (setup-dev never installed Rust dependencies); it supplies cache paths (cargo registry index and cache, git db, `target`) and `Cargo.lock`. `NpmSpace` caches `~/.npm` only, since `npm ci` deletes `node_modules`.
- Bun keeps `bun install --frozen-lockfile` as the ticket says; the prototype's `--ignore-scripts` is left out.
