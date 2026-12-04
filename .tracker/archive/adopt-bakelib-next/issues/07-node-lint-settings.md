# 07: Node lint and typecheck settings

**What to build:** A Node project gets its `typecheck` script run by `bake lint`, and can rename or skip the lint and typecheck scripts with settings (spec: Settings, user stories 26, 27).

**Blocked by:** 06

**Status:** resolved

- [x] The stray-lockfile check, the lint script and the typecheck script are separate lint steps
- [x] `lint_script` (default `lint`) and `typecheck_script` (default `typecheck`) class attributes; each runs when set and present in `package.json`, and None skips it
- [x] Dry-run tests cover defaults, a renamed script, None, and a script missing from `package.json`
- [x] Docs mention the settings

## Comments

- `typecheck-script` is a fast step, like `lint-script` and `ty`: it runs the repo's own local typecheck and needs no network. A repo with a slow typecheck can move it with `dataclasses.replace`.
- The private `_lint_script()` is replaced by `_run_script_if_present(name)`, shared by both steps.
