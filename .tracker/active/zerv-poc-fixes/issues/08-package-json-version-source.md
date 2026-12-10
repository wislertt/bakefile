# `package.json` as a Version source

Type: task
Status: resolved
Blocked by: 03, 04

## What to build

`BaseNodeSpace` registers `<node_project_dir>/package.json` through `_get_version_sources`, the way RustSpace and PythonSpace register theirs: read `version`, write it keeping formatting and key order, honour the Dry run. A Bakebook with RustSpace, PythonSpace and BunSpace then checks all three agree. Staged in zerv `bakelib_next/spaces/node/space.py`.

## Acceptance criteria

- [ ] `bake version` in a BunSpace-only Bakebook reads `package.json`, not git
- [ ] Setting the version rewrites only the `version` value; a test compares the file byte for byte apart from it
- [ ] A mixed Bakebook reports a mismatch between `package.json` and the other Version sources
- [ ] Docs list `package.json` among the Version sources
