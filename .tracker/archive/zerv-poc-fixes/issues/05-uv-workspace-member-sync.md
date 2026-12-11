# PythonSpace keeps the whole uv workspace in the shared venv

Type: task
Status: resolved
Blocked by: 04

## What to build

The uv workspace member decisions in the spec. From a member, `uv sync` uninstalls the root package and the other members. Staged in zerv `bakelib_next/spaces/python/space.py` (`_uv_root`, `_is_uv_workspace_member`, `_uv_sync`, `_uv_version_command`).

- The uv root: the nearest `pyproject.toml` at or above the Project folder with `[tool.uv.workspace]`, else the Project folder.
- Install and update sync with `--directory <uv root>` (when not `.`) and, in a member, `--all-packages`; `uv lock --upgrade` runs at the uv root.
- `uv version` gets `--no-sync` in a member.
- The required tools' venv path comes from the uv root.

## Acceptance criteria

- [ ] In a two-member workspace layout, install, update and `uv version` commands match the above; tests cover a member and a non-member
- [ ] Outside a workspace, the commands stay as today
