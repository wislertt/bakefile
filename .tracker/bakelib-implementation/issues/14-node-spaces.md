# 14: Node Spaces: BaseNodeSpace, BunSpace, NpmSpace

Status: ready-for-agent

Blocked by: 02

Spec: [bakelib restructure](../spec.md). Decided in: [Which new Spaces bakelib will ship](../../bakelib-restructure/issues/05-new-spaces-in-bakelib.md).

**What to build:** a Node repo composes `BaseNodeSpace` with an explicit package manager and gets setup, lint, test and build through its own `package.json` scripts.

- [ ] New `spaces/node` group
- [ ] `BaseNodeSpace(BaseSpace)`: node through mise, the Node gitignore template, `lint`, `test`, `build` through `package.json` scripts
- [ ] `BunSpace` and `NpmSpace` add install, update and their lockfile; no lockfile detection
- [ ] `lint` fails on another package manager's lockfile, naming it
- [ ] CLI-seam tests for each manager, the stray-lockfile failure and script forwarding; expected `.gitignore` per Space if it changes
- [ ] Exported; glossary if needed, docs-site page, README
