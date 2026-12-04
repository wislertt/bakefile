# 04: ty search path in bakefile lint

**What to build:** A standalone `bakefile.py` that imports a local package (like a staging package) passes `bakefile lint` without a `ty: ignore` (spec: bakefile lint, user story 60).

**Blocked by:** None (can start immediately)

**Status:** resolved

- [x] The `ty` run of `bakefile lint` passes the bakefile's directory as an extra search path
- [x] A test shows a bakefile importing a sibling package passes the `ty` check
- [x] Existing `bakefile lint` behaviour is otherwise unchanged

## Comments

Cause: for a bakefile with PEP 723 inline script metadata, `ty` treats it as a script and drops the first-party root (the project directory) from module resolution, so a sibling package is not found. Fix: `run_ty_check` adds `--extra-search-path .` (cwd is the bakefile's directory), in both whole-project and `-b` modes. Test: `tests/unit/bake/cli/bakefile/test_lint.py::test_lint_ty_resolves_sibling_package` runs the real `bakefile lint` on an inline bakefile importing a sibling package.
