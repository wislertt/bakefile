# bakelib fixes from the zerv proof of concept

Status: ready-for-agent

Absorbs the backlog notes `zerv-poc-findings.md` (raised 2026-12-07 from two zerv proofs of concept on bake 0.0.96) and `zerv-typed-errors.md` (raised 2026-12-06). zerv now carries most of these fixes in its `bakelib_next/` staging package; zerv's layout decision is its `docs/adr/0002-one-folder-per-language.md`. The zerv specs the notes pointed to were deleted in zerv commit `9ed6f1c` and can be read only at `9ed6f1c^`.

## Problem Statement

A Downstream repo with one folder per language (zerv: a root Bakebook whose RustSpace, PythonSpace and BunSpace work in `rust/`, `python/` and `nodejs/`) cannot use bakelib's stack Spaces as shipped:

- A stack Space assumes its manifest sits next to the `bakefile.py`. A Space cannot point at a subfolder, so its lint, tests, CI cache keys and lockfile checks look in the wrong place.
- RustSpace reads the version from the root `Cargo.toml`, which in a virtual workspace has no `[package]`: `KeyError: 'package'`.
- PythonSpace's `uv sync` from a uv workspace member uninstalls the root package and the other members from the shared venv.
- Node Spaces have no Version source, so a Bakebook cannot check that its npm package agrees with its crate and wheel.
- BunSpace adds `--ignore-scripts` in CI only when the install command is exactly `BUN_INSTALL`, so a subclass that changes the command silently runs dependency lifecycle scripts in CI. NpmSpace has the same shape.
- A Dry run still changes disk: RustSpace deletes `~/.rustup/tmp` and rewrites `Cargo.toml`, the PyPI and crates publishers delete `dist/` and `target/package`.
- The oxfmt lint step fails with exit 2 in a folder with no file it formats.
- `bake foreach` sets `VIRTUAL_ENV=""` in the child, and maturin reads the empty string as a venv at `bin/python`.

Separately, `_versioning.py` works around an older zerv with message matching and a hand-built untagged flow. zerv 0.8.49 ships typed errors (`zerv.ZervError` with `.kind`) and `zerv.flow(..., fallback_tag_version=...)`, which replace both.

## Solution

Each stack Space gets a Project folder, a class attribute relative to the Bakebook (`python_project_dir`, `rust_project_dir`, `node_project_dir`, default `"."`), so three Spaces in one Bakebook each have their own. Every command, path, CI cache entry and lockfile check of that Space follows it; a workspace lockfile, `target/` or `.venv` is found at the nearest folder at or above the Project folder.

On top of the Project folder: PythonSpace syncs a uv workspace member from the workspace root with `--all-packages`; RustSpace reads the crate's own manifest and falls back to `[workspace.package].version`; Node Spaces gain a `package.json` Version source.

Every change on disk a Space makes honours the Dry run: it goes through `ctx.run`, or it prints `Would …` under `-n` and skips the change.

BunSpace and NpmSpace add `--ignore-scripts` to every install segment of the CI install command, whatever its exact text. The oxfmt step passes `--no-error-on-unmatched-pattern`. `bake foreach` removes `VIRTUAL_ENV` from the child env instead of setting it to `""`.

`_versioning.py` uses zerv's typed errors and fallback, and the `zerv-version` lower bound rises to 0.8.49. Breaking change: a shallow clone with no visible tag raises zerv's `ShallowRepository` error instead of counting from `0.0.0`.

The goal is a bakelib release that lets zerv delete `bakelib_next/` and every workaround in its bakefiles. The deletion itself is zerv's work, tracked in zerv.

## User Stories

1. As a Downstream repo author with one folder per language, I want to point each stack Space at its own Project folder, so that one root Bakebook runs Rust, Python and Node work in their subfolders.
2. As that author, I want lint, test, update and version commands to run in the Project folder, so that each tool finds its manifest.
3. As that author, I want CI cache paths and keys to follow the Project folder and the workspace root, so that generated CI caches the real `.venv`, `target/` and lockfiles.
4. As that author, I want the stray lockfile check to see a lockfile in a parent folder, so that a workspace lockfile above the package is not reported missing.
5. As an author of a uv workspace member, I want bake's sync to keep every member and the root package in the shared venv, so that the next run does not fail with `ModuleNotFoundError`.
6. As an author of a crate in a Cargo virtual workspace, I want `bake version` to read and write the crate's version, including one inherited from `[workspace.package]`, so that moving the crate into a subfolder does not break versioning.
7. As an author shipping a crate, a wheel and an npm package at one version, I want `package.json` to be a Version source, so that bake checks all three agree and sets all three.
8. As a security-minded author, I want CI installs to skip dependency lifecycle scripts even when I change the install command, so that a subclass cannot silently turn the protection off.
9. As an operator, I want `bake -n` to change nothing on disk, so that a Dry run is safe to try anywhere.
10. As an author of a folder with no file oxfmt formats, I want the oxfmt step to pass, so that I need no `--exclude oxfmt`.
11. As an author of a MetaBakebook, I want a SubBakebook's `maturin develop` to work under `bake foreach`, so that it behaves as it does under `bake -C`.
12. As a bakelib user, I want versioning errors from zerv matched by kind, not by message text, so that a zerv wording change cannot break `bake version`.
13. As a CI author, I want a shallow clone with no visible tag to fail loudly, so that I never publish a silently wrong `0.0.x`.

## Implementation Decisions

### Project folder

- A `ClassVar[str]` per stack Space: `python_project_dir`, `rust_project_dir`, `node_project_dir`, default `"."`. `""` and `"."` both mean the Bakebook's own folder. One name per Space, because one Bakebook can inherit several stack Spaces.
- Shared helpers in `bakelib.utils`: a path inside the Project folder, the `cwd` for `ctx.run` (`None` at the root), and a find-up lookup that returns the nearest existing match at or above the Project folder. The staged versions are `bakelib_next/utils/project_dir.py` and `sets.py` in zerv.
- What follows the Project folder:
    - PythonSpace: lint steps, test commands, `uv version`, the required tools' venv path (from the uv root).
    - RustSpace: lint steps, `cargo update`, the manifest it reads for the version.
    - Node Spaces: scripts, update, install (`--cwd`), the stray lockfile check (walks parent folders).
    - The lint steps from `BaseSpace` take a `cwd`.
    - CI: the cache paths and keys for `.venv`, `uv.lock`, `target`, `Cargo.lock`, `node_modules`, `bun.lock` and `package.json`, found with find-up.
- Repo-level content (managed files, git hooks, workflows) stays with the Root bakebook. The Project folder moves only the stack's own tool work.

### uv workspace member

- The uv root is the nearest `pyproject.toml` at or above the Project folder that has `[tool.uv.workspace]`; without one it is the Project folder.
- In a member, install and update sync with `--directory <uv root> --all-packages`, `uv lock --upgrade` runs at the uv root, and `uv version` gets `--no-sync`.

### Version sources

- RustSpace reads `<rust_project_dir>/Cargo.toml`. With `version.workspace = true` it reads and writes `[workspace.package].version` in the nearest workspace manifest above.
- `BaseNodeSpace` registers `package.json` through `_get_version_sources`, the same way the other Spaces do; it writes `version` keeping formatting and key order.

### Dry run

- Rule: a Space changes disk only through `ctx.run`, or checks the Dry run and prints `Would remove <path>` / `Would set version <v> in <file>` instead.
- Known offenders: the rustup temp cleanup (also on retry), RustSpace's `Cargo.toml` write, `PyPIPublisher` (`dist/`), `CratesPublisher` (`target/package`). The ticket audits every Space for others; PythonSpace's version write already goes through `ctx.run`.

### CI install scripts

- The flag is added to every `bun install`, `bun i`, `bun add` (and `npm ci`, `npm install`) segment of the CI install commands, by matching the command's words, not the whole string.

### zerv typed errors

- `_git_flow` catches `zerv.ZervError` and checks `kind == "VcsNotFound"`; `_untagged_flow`, `_git()`, the `subprocess` import, `_NOT_A_GIT_REPO` and `_NO_REACHABLE_TAG` go, replaced by `zerv.flow(..., fallback_tag_version="0.0.0")`.
- `zerv-version>=0.8.49`.
- Every bakefile workflow checkout that computes a version uses `fetch-depth: 0`.
- Breaking change, marked `!` in the commit; the release note names the shallow clone error.

## Testing Decisions

- Test behaviour through a Space's commands with `ctx.run` mocked or a dry `ctx`, as the existing Space tests do; port zerv's tests under `tests/unit/bakelib_next/` where they exist.
- Project folder: one test per Space with a subfolder layout, checking the commands' `cwd` and the generated CI cache entries; one with a workspace lockfile above the Project folder.
- uv: a two-member workspace layout checks the sync and `uv version` commands.
- Rust: a virtual root with a crate in `rust/`, and a crate inheriting its version.
- Dry run: one test per offender that the path or file is unchanged and `Would …` is printed.
- Bun and npm: a subclass that changes the install command still gets `--ignore-scripts`.
- `foreach`: the child env has no `VIRTUAL_ENV` key.
- Versioning: mocks raise `zerv.ZervError` with a `kind`; the untagged fallback cases go.

## Out of Scope

- Deleting `bakelib_next/` and the workarounds in zerv.
- `bake --help` exiting 0 on a load failure: already fixed on `main` (`src/bake/cli/common/obj.py`, test `tests/unit/bake/cli/bake/test_load_errors.py`).
- A Project folder for Spaces other than the stack Spaces.

## Further Notes

- zerv already pins `bakefile>=0.0.101`; its `_compat.py` copies method bodies from 0.0.96. Compare against current `main` when porting, not against the copies.
- The staged fixes are references, not drop-ins: write each fix where bakelib's structure puts it.
