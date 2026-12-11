# A Project folder per stack Space

Type: task
Status: resolved

## What to build

The Project folder decisions in the spec: `python_project_dir`, `rust_project_dir`, `node_project_dir` (`ClassVar[str]`, default `"."`), and the helpers in `bakelib.utils` (path in the folder, `cwd` for `ctx.run`, find-up). Staged in zerv: `bakelib_next/utils/{project_dir,sets}.py`, `spaces/base/_lint.py`, `spaces/{python,rust,node}/space.py`, `_compat.py`.

- Lint steps from `BaseSpace` take a `cwd`.
- PythonSpace: lint, `_test`, `test`, `test_all`, `test_integration`, `uv version` run in the Project folder; the required tools' venv path comes from the folder (the uv root comes in ticket 05).
- RustSpace: lint and `cargo update` run in the Project folder; `_get_cargo` reads its `Cargo.toml` (the virtual workspace fallback is ticket 06).
- Node Spaces: scripts, update and install (`--cwd`) run in the Project folder; the stray lockfile check walks parent folders.
- CI: cache paths and keys for `.venv`, `uv.lock`, `target`, `Cargo.lock`, `node_modules`, `bun.lock`, `package.json` follow the folder, found with find-up.
- Docs: the Project folder on `docs/site/bakelib/spaces.mdx`, with the one-folder-per-language example.

At the default `"."`, every command and generated file stays byte-identical to today.

## Acceptance criteria

- [ ] Each stack Space with a subfolder Project folder runs its commands there and writes its CI cache entries for it; a test per Space
- [ ] A workspace lockfile above the Project folder is found by find-up and by the stray lockfile check
- [ ] With the default, generated CI and managed files have no Drift (snapshot tests unchanged)
- [ ] Docs describe the three attributes
