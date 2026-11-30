# 14: Node Spaces: BaseNodeSpace, BunSpace, NpmSpace

Status: resolved

Blocked by: 02

Spec: [bakelib restructure](../spec.md). Decided in: [Which new Spaces bakelib will ship](../../bakelib-restructure/issues/05-new-spaces-in-bakelib.md).

**What to build:** a Node repo composes `BaseNodeSpace` with an explicit package manager and gets setup, lint, test and build through its own `package.json` scripts.

- [x] New `spaces/node` group
- [x] `BaseNodeSpace(BaseSpace)`: node through mise, the Node gitignore template, `lint`, `test`, `build` through `package.json` scripts
- [x] `BunSpace` and `NpmSpace` add install, update and their lockfile; no lockfile detection
- [x] `lint` fails on another package manager's lockfile, naming it
- [x] CLI-seam tests for each manager, the stray-lockfile failure and script forwarding; expected `.gitignore` per Space if it changes
- [x] Exported; glossary if needed, docs-site page, README

## Comments

- 2026-11-28: `BaseNodeSpace` names its manager through `_package_manager()` (unimplemented on the base) and runs scripts with `_run_script(name)`; the known lockfiles sit in `LOCKFILES` in `spaces/node/space.py`, so a pnpm or yarn Space adds a subclass and nothing else. `lint` skips a missing `lint` script; `test` and `build` report not available. No `@<Space>` gitignore expected file: the template is unchanged and only its `Node` value differs, covered by a sync test. The bakebook README has no Space section, so only the glossary (**Stray lockfile**) and the docs site (`bakelib/node`) changed.
