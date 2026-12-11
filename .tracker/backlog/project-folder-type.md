# A Project folder type for the stack Spaces

Status: needs-triage

Raised on 2026-12-10 in the review of the develop into main release PR. Extended the same day to cover everything in one pass. A big item: promote with `/grill-with-docs`, then `/to-spec`.

## Problem

Each stack Space has its own copy of the same Project folder helpers, so a new stack Space copies them again:

- Run in the folder: `_node_run`, `_python_run`, `_rust_run` (and only `_node_run` takes `CmdType`).
- Path in the folder: `_node_path`, `_python_path`, `_cargo_toml`.
- Cache folder from the lockfile: `Path(find_up(...)).parent.as_posix()` in `NodeSpace` and `RustSpace`.
- Nearest manifest with a workspace: `_uv_root` in `PythonSpace` and `_workspace_cargo_toml` in `RustSpace`.

A Project folder is also a plain `str` where `""` and `"."` both mean the Bakebook's own folder, so `or "."` checks repeat (`ROOT_PROJECT_DIRS` in `src/bakelib/utils/project_dir.py`, `Path(self.python_project_dir or ".")` twice in `PythonSpace`).

## Why it is worth doing

A task runner at the repo root with the code in subfolders (`backend/` and `frontend/`, or `rust/`, `python/` and `nodejs/` for a Rust core with bindings) is a common layout. Make (`-C`), Taskfile (`dir:`) and just (`[working-directory]`, `mod`) all support it. Every new stack Space (Go, Terraform as a Space) would copy the helpers a fourth time.

## Scope

- A small Project folder type (path, run, find up) that normalises the root (`""`, `"."`) once.
- Move `NodeSpace`, `PythonSpace` and `RustSpace` onto it. Delete `ROOT_PROJECT_DIRS` and every `or "."`.
- Rename `utils/project_dir.py` and the `test_*project_dir.py` files to the glossary term.
- Docs: a "Project folder or child bakefile?" section in `docs/site/bakelib/spaces.mdx`. A Project folder suits one repo with one version and several stacks in subfolders; a child bakefile suits units that build and release on their own.
- Update zerv in the same pass (see Downstream).

## Open

- Public API: keep `*_project_dir: ClassVar[str]` as what users set and build the type from it (non-breaking), or expose the type? Where does normalisation run, since a ClassVar cannot be checked on assignment (a property, or `__init_subclass__`)?
- Keep `_node_run`, `_python_run`, `_rust_run` and `_cargo_toml` as thin wrappers? zerv calls them.
- One `run` signature taking `CmdType` for every Space.
- Workspace lookup: `_uv_root` returns a folder `str` and falls back to the Project folder; `_workspace_cargo_toml` returns a manifest `Path` and raises when none is found. One method with a predicate and a fallback, or keep the two separate?
- Export the type from `bakelib`, so downstream mixins stop building `Path(self.node_project_dir)` by hand?
- `.tracker/active/zerv-poc-fixes/spec.md` puts a Project folder for Spaces other than the stack Spaces out of scope. Does that still hold?

## Downstream: zerv

The only repo using Project folders today (`bakefile.py`: `rust_project_dir = "rust"`, `python_project_dir = "python"`, `node_project_dir = "nodejs"`).

- Calls the helpers: `scripts/mixins/crate.py` (`_rust_run`, `_cargo_toml`), `npm.py` (`_node_run`), `testing.py` and `wheel.py` (`_python_run`).
- Builds paths by hand: `npm.py` (`Path(self.node_project_dir)`).
- Has its own copy of the run helper: `wheel.py` (`_project_dir: str = "."`, passed as `cwd=`).

Try the change on zerv with a real `bake` run before release, with the editable `bakefile = {path = "../bakefile", editable = true}` source in zerv's `pyproject.toml`.

### Update zerv once this lands

- `pyproject.toml`: raise `bakefile>=` to the release with the type.
- `bakefile.py`: change the three `*_project_dir` settings only if the public API changes.
- `crate.py`: move `_rust_run(...)` and `_cargo_toml()` to the type's run and path, unless the wrappers stay.
- `testing.py`, `wheel.py` (`_pre_publish_setup`): the same for `_python_run(...)`.
- `npm.py`:
    - `test_js`: `Path(self.node_project_dir) / JS_LCOV` and `_normalize_lcov(lcov, Path(self.node_project_dir))` use the type's path.
    - `smoke_js`: `Path(self.node_project_dir).resolve()` for the `ctx.run(..., cwd=package)` call uses the type's run.
    - `_node_run(...)` calls move like the others.
- `wheel.py`:
    - `PyPIPublisher` drops its own `_project_dir: str = "."` and takes the Project folder from `WheelMixin.get_publisher`. Its `maturin sdist ... cwd=self._project_dir` call uses the type's run.
    - `_build_wheel(ctx, target, project_dir)` and `_dist_from(project_dir)` take the type instead of a `str`.
    - `_pre_publish_setup`: `Path(self.python_project_dir, "src")` uses the type's path.
- Run zerv's `bake lint`, `bake test`, `bake test-js` and a `--dry-run` publish to check nothing moved.

## Where to look

- `src/bakelib/utils/project_dir.py`
- `src/bakelib/spaces/{node,python,rust}/space.py`
- `tests/unit/bakelib/utils/test_project_dir.py`, `tests/unit/bakelib/spaces/{node,python,rust}/test_*_project_dir.py`
- `docs/site/bakelib/spaces.mdx`, `docs/site/bakelib/node.mdx`, `docs/reference/GLOSSARY.md`
- `.tracker/active/zerv-poc-fixes/spec.md`: the spec that added Project folders.
