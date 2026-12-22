# Removing a dependency without upgrades takes three `uv lock` commands

Label: Repeated work
Seen: 2026-12-22 (`2026-12-22-drop-orjson.md`)

The run used `uv lock`, `uv lock --project examples/python-package` and `uv lock --script examples/simple/bakefile.py`, since `bake update` also upgrades the other dependencies.
