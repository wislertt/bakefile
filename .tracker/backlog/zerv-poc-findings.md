# bake findings from the zerv proof of concept

Status: needs-triage

Bugs and gaps found on 2026-12-07 in two zerv proofs of concept (bake 0.0.96): the first with a root MetaBakebook and `rust/`, `python/`, `nodejs/` sub-Bakebooks, the second with one root Bakebook whose RustSpace, PythonSpace and BunSpace read those subfolders. Sections marked "Staged fix" are carried in zerv's `bakelib_next/` until they move here. Each section was its own backlog note and keeps its text; each can become its own ticket when a spec takes it.

<!-- was foreach-clears-virtual-env.md -->

## `bake foreach` clears VIRTUAL_ENV, which breaks `maturin develop` in a sub-Bakebook

Status: needs-triage

Raised on 2026-12-07 from a zerv proof of concept (root MetaBakebook with `rust/`, `python/`, `nodejs/` sub-Bakebooks, bake 0.0.96). Found while evaluating zerv's move to one folder per language; see zerv's ADR on the repo layout once written.

### What happens

`bake foreach test` runs each SubBakebook as its own `bake -C <dir>` process with `VIRTUAL_ENV=""` in its env. A sub-Bakebook whose test step runs `maturin develop` (maturin `bindings = "bin"` package in `python/`, member of a uv workspace whose `.venv` sits at the repo root) then fails:

```
Failed to find a python interpreter from `bin/python`
```

maturin reads `VIRTUAL_ENV`, gets the empty string, and resolves `bin/python` relative to cwd. Running the same command directly (`cd python && bake test`, or `bake -C python test`) works, because `VIRTUAL_ENV` is either set correctly or unset.

### Where

`src/bake/ui/run/batch.py`, `spawn_env()`: `env: dict[str, str] = {"VIRTUAL_ENV": ""}`. The intent (per its docstring) is to stop a parent PEP 723 script env leaking into the child bake. An empty string is not the same as unset for tools like maturin.

### Repro

1. Repo with root `pyproject.toml` as a uv workspace (`[tool.uv.workspace] members = ["python"]`), `python/pyproject.toml` a maturin `bindings = "bin"` package, root `.venv`.
2. `python/bakefile.py` with a `PythonSpace` bakebook whose `test` runs `maturin develop`.
3. Root `bakefile.py` with `MetaBakebook` declaring `SubBakebook("python")` and a `test` foreach command.
4. `bake foreach test` fails as above; `bake -C python test` passes.

Workaround used in the POC: `uv run maturin develop --uv`.

### Direction

Remove `VIRTUAL_ENV` from the child env (pop it) instead of setting it to `""`, if the spawn API allows unsetting; otherwise point it at the child's resolved venv. Add a regression test that spawns a child whose step reads `VIRTUAL_ENV`.

<!-- was uv-sync-in-workspace-member.md -->

## PythonSpace `uv sync` in a uv workspace member removes the root package from the shared venv

Status: needs-triage

Raised on 2026-12-07 from a zerv proof of concept (bake 0.0.96). Matters for any repo that puts a Non-root bakebook with `PythonSpace` inside a uv workspace member, such as zerv's planned `python/` folder next to a root `pyproject.toml` that is the workspace root.

### What happens

Layout: root `pyproject.toml` is a uv workspace root (members `["python"]`) and is itself an installable package (in the POC it ships a `bakelib_next/` staging package and shared helpers used by the bakefiles). `python/` is a member with its own `PythonSpace` bakebook. The venv is the root `.venv`.

Running `bake setup-dev` (or anything that reaches the install step) inside `python/` runs `uv sync --all-extras --all-groups --frozen`. From a member directory, uv syncs only that member, so it uninstalls the root package from the shared venv (uv prints `- poc-root`). The next bake run that imports from the root package fails with `ModuleNotFoundError` until a root sync reinstalls it. bake's own re-sync then happens inside the same process, so the first run after it still fails and the second passes.

### Where

`src/bakelib/spaces/python/space.py`:

- `_get_install_commands()`: `"uv sync --all-extras --all-groups --frozen"` (line ~202)
- the update step: `self.ctx.run("uv sync --all-extras --all-groups")` (line ~243)

### Repro

1. Root `pyproject.toml` with `[tool.uv.workspace] members = ["python"]` and a buildable root package; `python/pyproject.toml` member; one root `.venv`.
2. `python/bakefile.py` with `PythonSpace`.
3. `cd python && bake setup-dev`; watch uv remove the root package.

### Direction

When the Bakebook's project is a uv workspace member (uv reports a workspace root above cwd), sync with `--all-packages` (or run from the workspace root) so the shared venv keeps every member. Decide whether this is the Space's job or a documented setting. Cover it with a test using a two-member workspace.

<!-- was help-exits-zero-on-load-failure.md -->

## `bake --help` exits 0 when the bakefile fails to load

Status: needs-triage

Raised on 2026-12-07 from a zerv proof of concept (bake 0.0.96).

### What happens

When `bakefile.py` fails to load (in the POC: a Non-root bakebook listing a root-only Space such as `PreCommitSpace`, which raises a `BakebookError` saying it only works at the repo root), `bake --help` still exits 0. The load error is printed, but scripts and CI that use `bake --help` as a cheap "does this bakefile load" check get a false pass. `bake <command>` does fail correctly.

### Repro

1. In a folder below the git root, write a `bakefile.py` whose bakebook inherits `PreCommitSpace`.
2. `bake --help; echo $?` prints the error and `0`.
3. `bake lint; echo $?` fails non-zero.

### Direction

Make `--help` exit non-zero when the bakebook could not be loaded (it can still print the generic bake help). Find where the CLI catches the load error before rendering help (`src/bake/cli/bake/main.py` is the entry point). Add a CLI test.

<!-- was oxfmt-fails-on-no-matching-files.md -->

## The oxfmt lint step fails in a folder with no files it formats

Status: needs-triage

Raised on 2026-12-07 from a zerv proof of concept (bake 0.0.96).

### What happens

Every Space's lint includes the `oxfmt` step from `BaseSpace`. It runs `oxfmt "**/*.{<OXFMT_SUFFIXES>}"`. In a Non-root bakebook whose folder has no matching files (a `rust/` crate folder or a `python/` package folder in a one-folder-per-language repo), oxfmt exits 2 for "no files matched", so `bake lint` fails although there is nothing to format. The POC had to `--exclude oxfmt` in those folders.

### Where

`src/bakelib/spaces/base/_lint.py`, `_oxfmt()`: `self.ctx.run(f'oxfmt "**/*.{{{",".join(OXFMT_SUFFIXES)}}}"')`.

### Repro

1. A folder below the git root holding only `Cargo.toml` and `src/*.rs`, with a `bakefile.py` using `RustSpace`.
2. `bake lint` there: the oxfmt step fails with exit 2.

### Direction

Treat "no files matched" as a pass: check for a matching file first, or use an oxfmt flag that tolerates an empty match if one exists (check `oxfmt --help` for something like `--no-error-on-unmatched-pattern`). Add a test with an empty folder.

<!-- was rustup-temp-cleanup-ignores-dry-run.md -->

## RustSpace deletes `~/.rustup/tmp` even under `bake -n` (dry run)

Status: needs-triage

Raised on 2026-12-07 from a zerv proof of concept (bake 0.0.96).

Staged fix: zerv will carry it in its `bakelib_next/` Staging package (zerv spec `.tracker/language-folders/`). Move that fix and its test here, then delete it from zerv.

### What happens

`bake -n setup-dev` (dry run) in a Bakebook with `RustSpace` still deleted `~/.rustup/tmp`. A dry run should change nothing on disk. The folder is only a cache, so no data was lost, but it is outside the project and the user asked for no changes.

### Where

`src/bakelib/spaces/rust/space.py`:

- `run_rustup_update()` calls `_cleanup_rustup_temp_dirs()` directly, before calling `run_fn("rustup update", ...)`. The cleanup is plain Python (`shutil`-style deletes of `~/.rustup/tmp` and `~/.rustup/downloads`), not routed through `ctx.run`, so the dry-run switch never sees it.
- `_cleanup_rustup_temp()` (the tenacity `before_sleep` hook) has the same issue on retries.

### Repro

1. Any Bakebook inheriting `RustSpace`, rustup installed, `~/.rustup/tmp` non-empty.
2. `bake -n setup-dev` (or a run that reaches the rustup update step with `-n`).
3. `~/.rustup/tmp` is gone afterwards.

### Direction

Skip `_cleanup_rustup_temp_dirs()` when the context is a dry run (print what would be removed instead), or move the cleanup into the same dry-run-aware path as `ctx.run`. Add a test that a dry run leaves the dirs in place.

<!-- was rust-set-version-ignores-dry-run.md -->

## RustSpace writes the version into Cargo.toml even under `bake -n`

Status: needs-triage

Raised on 2026-12-07 from a zerv proof of concept (bake 0.0.96).

Staged fix: zerv will carry it in its `bakelib_next/` Staging package (zerv spec `.tracker/language-folders/`). Move that fix and its test here, then delete it from zerv.

### What happens

`bake -n version 9.9.9` (dry run) in a Bakebook with `RustSpace` rewrites `Cargo.toml`: the file says `version = "9.9.9"` afterwards. A dry run should change nothing on disk.

### Where

`src/bakelib/spaces/rust/space.py`, `_set_version_in_cargo_toml`: it edits the file with Python (tomlkit-style read and write), not through `ctx.run`, so the dry-run switch never sees it. Check the Python and Node version setters for the same pattern.

### Repro

1. A folder with `Cargo.toml` at `version = "1.0.0"` and a `bakefile.py` with `bakebook = RustSpace()` (or a class inheriting it).
2. `bake -n version 9.9.9`.
3. `Cargo.toml` now says 9.9.9.

### Direction

When the context is a dry run, print the change it would make and skip the write. Add a test per version setter.

<!-- was bun-ci-ignore-scripts-string-match.md -->

## BunSpace adds `--ignore-scripts` in CI only when the install command is exactly `BUN_INSTALL`

Status: needs-triage

Raised on 2026-12-07 from a zerv proof of concept (bake 0.0.96).

Staged fix: zerv will carry it in its `bakelib_next/` Staging package (zerv spec `.tracker/language-folders/`). Move that fix and its test here, then delete it from zerv.

### What happens

`BunSpace._get_ci_install_commands` (via `_skipping_lifecycle_scripts(commands, install)` in `src/bakelib/spaces/node/space.py`) appends `--ignore-scripts` by finding the command string equal to the `BUN_INSTALL` constant (`bun install --frozen-lockfile`). A subclass that changes the install command (for example `bun install --frozen-lockfile --cwd nodejs` for a package in a subfolder) silently loses `--ignore-scripts` in generated CI, so dependency lifecycle scripts run in CI. NpmSpace has the same shape with `NPM_INSTALL`.

### Repro

1. Subclass `BunSpace` and override `_get_install_commands` to return `["bun install --frozen-lockfile --cwd nodejs"]`.
2. Generate CI (or call `_get_ci_install_commands()`): no `--ignore-scripts`.

### Direction

Build the install command from parts (a method returning the install argv, with CI adding the flag), instead of matching strings. Add a test with a subclass that changes the command.

<!-- was node-package-json-version-source.md -->

## Node Spaces have no `package.json` version source

Status: needs-triage

Raised on 2026-12-07 from a zerv proof of concept (bake 0.0.96).

Staged fix: zerv will carry it in its `bakelib_next/` Staging package (zerv spec `.tracker/language-folders/`). Move that fix and its test here, then delete it from zerv.

### What happens

`RustSpace` reads and sets the version in `Cargo.toml`, `PythonSpace` in `pyproject.toml`. `BunSpace` and `NpmSpace` have no version source, so:

- a Bakebook with only `BunSpace` falls back to git for `bake version` (`0.0.1-alpha.<n>...`);
- `_get_consistent_version((RustSpace, PythonSpace, BunSpace))` cannot check that an npm package agrees with the crate and the wheel (zerv ships all three at one version).

### Direction

Add a `package.json` version source to `BaseNodeSpace` (read `version`, set it preserving formatting and key order), registered the same way `PythonSpace` registers `pyproject.toml`. Respect dry run when setting (see `rust-set-version-ignores-dry-run.md`).

<!-- was consistent-version-virtual-workspace.md -->

## `_get_consistent_version` raises `KeyError 'package'` on a virtual workspace root

Status: needs-triage

Raised on 2026-12-07 from two zerv proofs of concept (bake 0.0.96).

Staged fix: zerv will carry it in its `bakelib_next/` Staging package (zerv spec `.tracker/language-folders/`). Move that fix and its test here, then delete it from zerv. It comes with the per-Space project dir work: RustSpace reads the crate's own `Cargo.toml`, not the workspace root's.

### What happens

When the root `Cargo.toml` is a virtual workspace (`[workspace] members = ["rust"]`, no `[package]`), `RustSpace._get_cargo` reads it and the version lookup fails with `KeyError: 'package'`. So `_get_consistent_version((RustSpace, PythonSpace))` breaks as soon as a repo moves its crate into a subfolder, which is the common layout for Rust + bindings repos (lancedb, delta-rs, git-cliff, turso).

### Direction

Let RustSpace point at the crate's manifest (a project dir per Space; zerv's staged version adds `rust_project_dir`), and support `version.workspace = true` by falling back to `[workspace.package].version`. Add tests for a virtual root and for an inherited workspace version.
