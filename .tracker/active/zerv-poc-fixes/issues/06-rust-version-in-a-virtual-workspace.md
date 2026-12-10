# RustSpace reads and writes the crate's version in a virtual workspace

Type: task
Status: resolved
Blocked by: 03, 04

## What to build

With a virtual workspace root (`[workspace] members = ["rust"]`, no `[package]`), the version lookup fails with `KeyError: 'package'`. RustSpace reads `<rust_project_dir>/Cargo.toml`; with `version.workspace = true` it reads and writes `[workspace.package].version` in the nearest workspace manifest above. The write keeps the Dry run from ticket 03. Staged in zerv `bakelib_next/spaces/rust/space.py` and `_compat.py`.

## Acceptance criteria

- [ ] `bake version` reads and sets the version for a crate in `rust/` under a virtual root
- [ ] A crate with `version.workspace = true` reads and sets `[workspace.package].version`
- [ ] Tests for both; a clear error when neither holds a version
