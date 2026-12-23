# 01: `release_age_days` for every updater

**What to build:** a repo sets `release_age_days = 1` and every updater it uses waits one day, whether bake, a person or an agent runs it. Unset, nothing changes. Build it as `../spec.md` says.

**Blocked by:** None (can start immediately).

Status: resolved

## Files

- `src/bakelib/spaces/base/_tools.py`: the setting `release_age_days: ClassVar[int | None] = None`, `mise.toml` and the PEP 723 block of `bakefile.py`.
- `src/bakelib/utils/_mise.py`: `mise lock --check` after `mise lock` and after `mise upgrade`.
- `src/bakelib/spaces/python/space.py` (uv), `src/bakelib/spaces/node/space.py` (`BunSpace` and `NpmSpace`) and `src/bakelib/spaces/rust/space.py` (cargo): each writes and checks its own tool's file.
- `src/bakelib/spaces/github_actions/space.py`: both uses of `ACTIONS_UP_MIN_AGE_DAYS`.
- `src/bakelib/spaces/misc/renovate.py` and its template.
- Docs: `docs/site/bakelib/spaces.mdx`, `docs/site/bakelib/managed-content.mdx` (Renovate, the 3 days of pin bumps), and the `setup-dev.md`, `update.md` and `lint.md` pages in `.agents/skills/verify-bakefile/features/`.

bakefile itself does not set it in this ticket: the maintainer's repos follow after the release.

## Acceptance criteria

- [x] Unset: no config file changes, there is no new lint failure, and `actions-up` still waits 3 days.
- [x] Set to 1: `bake setup-dev` writes the line of the spec's table for each tool in use (uv, npm, bun, cargo, mise, Renovate), keeps comments and other keys, and re-locks. A second run changes nothing.
- [x] Set: `actions-up` and the action pin bumps use the setting's value.
- [x] An existing value is never overwritten. `bake lint` fails on a different or missing value, naming the file and both values.
- [x] No message, log or error prints another line of `.npmrc`.
- [x] bake holds no exemption: none is written, read or forwarded, and no package name is special.
- [x] A one-off exemption survives the next `bake update` and `bake lint`, neither undone nor rejected, with a test per tool: mise by its flag, uv and npm by the entry of "One-off exemptions" in the spec.
- [x] The docs give that one-off route per tool, and say that uv undoes a flag used alone.
- [x] When `mise lock --check` fails after a lock or an upgrade, the `bake setup-dev` or `bake update` step fails and names the lock CI cannot install. This holds with the setting unset too.

## Tests

- Per tool, in the test folder of its Space under `tests/unit/bakelib/spaces/`: missing file, file with other content, existing value, second run, unset, lint equal, different and missing.
- One-off: unit tests that the uv and npm entries are left as they are and pass lint. An integration test with real uv and mise: a long delay, one package updated past it, then the commands of `bake update` and the lint check; the version stays.
- mise: a failing `mise lock --check` fails the step, in `tests/unit/bakelib/spaces/base/test_update_stepped.py` and its setup-dev counterpart.
- Renovate: expected files for set and unset, through `test_templates.py`.
- By hand before release: one run on zerv.

## Overlaps

Merges last: it touches the most Spaces, and its one-off route may still get an answer from the maintainer.

- `local-files-in-worktree`: `spaces.mdx` and `managed-content.mdx`, in other sections.
- `design-principles-factory`: the lint steps in `spaces.mdx` and `features/lint.md`.
- `bake.lock`: no change expected, since bakefile leaves the setting unset. If the Renovate template's rendered text moves, run `bake update-expected`.

Two more items are built now in their own worktrees from this branch:

- `.tracker/backlog/arbitre-skipped-lookups-pass.md`: also edits `src/bakelib/spaces/github_actions/space.py` (the `arbitre-online` lint step, not `ACTIONS_UP_MIN_AGE_DAYS`), its test and the lint steps in `spaces.mdx`.
- The two `.tracker/backlog/deploy-report-*.md` items: the deploy report section of `spaces.mdx` only.

## Comments

For the docs, from 2026-12-23:

- A bakebook that itself sits in a workspace member still gets a line with no effect, because the root lookup stops at the bakebook's folder. Not fixed.
- The line in `mise.toml` can be the repo's first `[settings]`, and mise then asks for `mise trust` on each machine.

Resolved on 2026-12-23, on the evidence of `test_release_age.py` (unit and integration), `test_untrusted_mise_config.py`, the unit tests of `spaces` and `utils`, `test_templates.py` (Renovate), a search of `src/` that finds no exemption key, a drive of the built wheel (lint for real, `setup-dev` and `update` as dry runs), and ed3fca43 for the docs. That an npm entry survives an update rests on unit tests with a recorded `npm update`, not on a real one. The run on zerv by hand, before the release, is still to do.
