# A Dry run changes nothing on disk

Type: task
Status: resolved

## What to build

The rule from the spec: a Space changes disk only through `ctx.run`, or checks the Dry run and prints `Would …` instead. Fix the known offenders and audit every Space under `src/bakelib/spaces/` for other Python-side writes and deletes.

- RustSpace: `run_rustup_update()` calls `_cleanup_rustup_temp_dirs()` directly, and the tenacity `before_sleep` hook does it again on retry. Under `-n`, print `Would remove` for each folder and skip the retry wrapper. Staged in zerv `bakelib_next/spaces/rust/space.py`.
- RustSpace: `_set_version_in_cargo_toml` writes with Python. Under `-n`, print the change and skip the write. Staged in zerv `bakelib_next/_compat.py`.
- `PyPIPublisher` removes `dist/`, `CratesPublisher` removes `target/package`. Under `-n`, print `Would remove`. Staged in zerv `bakelib_next/spaces/{python/pypi,rust/crates,lib/publisher}.py` (`echo_would_remove`).
- One shared helper for the `Would remove` line.

## Acceptance criteria

- [ ] Each offender leaves disk unchanged under `-n` and prints what it would do; a test per offender
- [ ] The audit's result is written under `## Comments` (what was checked, what else was fixed)

## Comments

- Audit of `src/bakelib/spaces/`: only the four known writes ignored a Dry run, now fixed. Accepted exception: `DvcSpace.gc` runs under `override_dry_run(False)`, so `bake -n` still fetches with prune and creates local branches; a code comment says why.
