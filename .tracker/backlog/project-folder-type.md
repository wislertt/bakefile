# A Project folder type for the stack Spaces

Status: needs-triage

Raised on 2026-12-10 in the review of the develop into main release PR.

Each stack Space has its own copy of the same Project folder helpers, so a new stack Space copies them again:

- Run in the folder: `_node_run`, `_python_run`, `_rust_run` (and only `_node_run` takes `CmdType`).
- Path in the folder: `_node_path`, `_python_path`, `_cargo_toml`.
- Cache folder from the lockfile: `Path(find_up(...)).parent.as_posix()` in `NodeSpace` and `RustSpace`.
- Nearest manifest with a workspace: `_uv_root` in `PythonSpace` and `_workspace_cargo_toml` in `RustSpace`.

A Project folder is also a plain `str` where `""` and `"."` both mean the Bakebook's own folder, so `or "."` checks repeat (`ROOT_PROJECT_DIRS` in `src/bakelib/utils/project_dir.py`).

A small Project folder type (path, run, find up) would hold these once. Rename `utils/project_dir.py` and the `test_*_project_dir.py` files to the glossary term at the same time.
