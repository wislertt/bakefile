# 09: Upgrade note, ADRs and the full check

Status: resolved

**What to build:** The release is ready to ship. The managed-content page has one upgrade note for this release, written from the upgrade recorded in ticket 01: it lists every block that was merged, renamed or moved, says that stored edits for those blocks are dropped and that `git diff` shows them, and gives the commands. ADR 0006 and ADR 0011 use the new first line and the new layout. No doc, test name or message still describes the list output or an `(editable)` comment as current behaviour. `GLOSSARY.md` does not change.

**Blocked by:** 03, 04, 07, 08

**Status:** resolved

- [x] The upgrade note matches what ticket 01 observed, block by block (and the landed code where it differs from the PoC: see the comments)
- [x] Following the note on a repo synced with the previous layout leaves `bake lint` green (10 of 11 steps as the temp project stands; `deptry` fails on it before and after the upgrade alike and passes with one config line: see the comments)
- [x] ADR 0006 and ADR 0011 are updated
- [x] A search of the repo finds no leftover wording about the list output, the old first line or `(editable)` comments as current behaviour
- [x] `bake lint --slow`, `bake test` and `bake mc sync` pass on the branch, with the results reported
- [x] bakefile's own Managed files are synced to the new layout

## Comments

Run on 2026-12-09. The temp repos are under `/tmp/mc-blocks-09.FVT2iB/`, with the scripts used.

### What was written

- **The upgrade note** is the section "Upgrade note" of `docs/site/bakelib/managed-content.mdx`, linked from the paragraph on the first line. It was written from the runs below, on the landed code, not from ticket 01's PoC. Differences from ticket 01's record: `trivy_scan_with` is now dropped with a note (renamed `trivy_scan_inputs`), so the hand fix of a doubled `with:` is gone; the `.gitignore` and `.pre-commit-config.yaml` plain lines are listed; the `after_test` refusal of ticket 06 and `set_default()` on a block that no longer exists are under "Company Spaces".
- **The note does not name a version.** It applies to a repo whose files start with the previous first line. 0.0.99 was the release on PyPI for these runs.
- **ADR 0006** has the new first line, **ADR 0011** the new section layout (block under the banner, pins with no comment), and **ADR 0009** no longer names `(editable)` marker lines.
- **Page.** The paragraph under "Authoring templates" about a comment a template has left out is now about a Template author's own template (that behaviour is still the engine's, `TestDroppedComments`), and the grammar example has no `(editable)` comment.
- **The search.** `(editable)` is left only in tests that write such a comment in their own test Template (allowed for a Template author) or assert it is absent, in `EDITABLE_COMMENT` of the template suite, in the "No comment markers" rule of the page, and in the upgrade note. The previous first line is left only in `TestPreviousFirstLine` and the upgrade note. Nothing describes the list output of `bake mc blocks <path>`. `GLOSSARY.md` is unchanged.

### The upgrade, following the note

Temp repo `repo`: a uv project with `bakefile[lib]==0.0.99` from PyPI in its dev group, bakebook `ZervFlowGitHubActionsSpace, SecurityGitHubActionsSpace, RenovateSpace, PythonSpace, PreCommitSpace` with `zerv_flow = ZERV_FLOW` (eleven Managed files), `bake mc sync` with 0.0.99, committed. Then the hand edits of ticket 01 (`edit_old_layout.py` and `stale_edit.py` in the notes directory), with no sync after them, so the lock was not current.

1. `bake mc lock` with 0.0.99: `✓ bake.lock: written`, exit 0. Committed.
2. Upgrade: dev group set to `bakefile[lib] @ file://<this worktree>`, `uv sync --reinstall-package bakefile`. `bake --version`: `bake 0.0.0 from .../repo/.venv/...`.
3. `bake mc sync`, exit 0:

```text
! .github/workflows/ci.yml: editable block 'concurrency' is no longer in the template, its content is dropped (git diff shows it)
! .github/workflows/ci.yml: editable block 'events' is no longer in the template, its content is dropped (git diff shows it)
! .github/workflows/ci.yml: editable block 'permissions' is no longer in the template, its content is dropped (git diff shows it)
! .github/workflows/lint.yml: editable block 'concurrency' is no longer in the template, its content is dropped (git diff shows it)
! .github/workflows/security.yml: editable block 'trivy_scan_with' is no longer in the template, its content is dropped (git diff shows it)
! oxfmt.config.ts: editable block 'ignore' is no longer in the template, its content is dropped (git diff shows it)
✓ .github/renovate.json5: written
✓ .github/workflows/cd.yml: written
✓ .github/workflows/ci.yml: written
✓ .github/workflows/lint.yml: written
✓ .github/workflows/security.yml: written
✓ .github/workflows/semantic-pull-request.yml: written
✓ .github/workflows/test.yml: written
✓ .gitignore: written
✓ .pre-commit-config.yaml: written
✓ .releaserc.mjs: written
✓ oxfmt.config.ts: written
```

`git diff` showed the six dropped edits as removed lines and every other edit kept in its new place (the jobs at the top of `jobs:` and of Checks, the steps, `lint_timeout` 45, `semantic_pull_request_timeout` 7, `gitleaks_env` above `GITHUB_TOKEN`, both renovate blocks, the oxfmt option, the gitignore line, the pre-commit options and hook). `oxfmt.config.ts` had no `ignorePatterns` line. The `.gitignore` section kept commit `34e7fdd2`, since the upstream commit had not moved.

4. The six edits put back by hand as the note says (`reapply.py`: three in `workflow_keys` of ci, `concurrency:` in `workflow_keys` of lint, `exit-code: "0"` in `trivy_scan_inputs`, `ignorePatterns: ["**/managed/"],` in `repo` of oxfmt). `bake mc sync`: `✓ bake.lock: written`, `✓ managed content up to date`, exit 0. A second `bake mc sync`: `✓ managed content up to date`. No `(editable)` in any Managed file.

5. `bake lint`, exit 1:

```text
✓ expired-migrations     0.0s
✓ pending-migrations     0.2s
✓ managed-content-drift  0.0s
✓ oxfmt                  0.1s
✓ toml-sort-mise         0.0s
✓ toml-sort-pyproject    0.2s
✓ ruff-format            0.1s
✓ ruff-check             0.1s
✓ ty                     0.3s
✗ deptry                 exit 1  0.3s
✓ jactionlint            0.2s
✗ lint  10 passed, 1 failed, 1 not run in 1.1s
```

The one failure is `deptry`: `bakefile.py:1:1: DEP003 'bakelib' imported but it is a transitive dependency` (and the same at line 8), because the temp project has bakefile only in its dev group. It fails the same way with 0.0.99 before the upgrade (run on a copy: `10 passed, 1 failed, 1 not run`, the same two lines), so it is not from the upgrade. The step not run is `jactionlint-online`, of the slow tier. jactionlint passed with warnings only (`ubuntu-latest` labels, one permission with no comment).

With `[tool.deptry.per_rule_ignores] DEP003 = ["bakelib"]` added to the temp `pyproject.toml`: `bake lint` exit 0, `✓ lint  11 passed, 1 not run`; `bake lint --slow` exit 0, `✓ lint  12 passed in 5.7s`.

Before step 3, `bake lint` with the new version reported `managed-content-drift` exit 1 with one `drift, differs from what its Spaces write now` line per file and ``run `bake mc sync` to update managed content``.

### `bake update` (developer decision 2)

The newer release was made visible to uv as a wheel: this worktree's source built as version 0.0.100 into a folder listed in `[tool.uv] find-links`, with the dev group loosened to `bakefile[lib]>=0.0.99`. Copy `repo-update`, with one more edit the lock had not seen (`lint_timeout` 45 to 50).

`bake update -ff` was run, not plain `bake update`: `-ff` keeps the project tier and leaves out `brew-update`, `brew-upgrade`, `brew-cleanup`, `mise-upgrade`, `uv-python-upgrade` and `uv-tool-upgrade`, which change the machine and not the repo. Exit 0, `✓ update  7 passed, 6 not run in 7.3s`:

- `managed-content-lock`: `✓ bake.lock: written` (with 0.0.99).
- `uv-upgrade`: `Updated bakefile v0.0.99 -> v0.0.100`, then `uv sync --all-extras --all-groups`.
- `managed-content-refresh`: the six notes and eleven `written` lines of step 3 above, by 0.0.100. `lint.yml` kept `timeout-minutes: 50`.

So `bake update` does steps 1 to 3 by itself, and the note says so. The plain commands were also run on a copy (`repo-pkg`: `bake mc lock`, `uv lock --upgrade-package bakefile`, `uv sync`, `bake mc sync`) with the same result.

### Other runs

- **Lock not current** (`repo-stale`, the edit above not locked, upgraded with `uv lock --upgrade` and `uv sync`): `bake mc sync` exit 2, ``✗ .github/workflows/lint.yml: managed header missing on a file bake.lock manages; run `bake mc sync --force` to overwrite it (git diff shows what is dropped)`` and `✗ nothing written`. `bake mc lock` of 0.0.100 prints nothing, exit 0, and the sync still fails. Recovery as the note says: `uv.lock` restored, `uv sync`, `bake mc lock` with 0.0.99, upgrade again, `bake mc sync`: eleven files written, `timeout-minutes: 50` kept.
- **`--force` instead** (`repo-force`): exit 0, the six notes, and `lint.yml` back at `timeout-minutes: 45`, the locked value, with no note for the lost edit.
- **Network blocked** (`repo-offline`, proxies set to a dead port): the upgrade sync exits 2 with `✗ could not read the latest commit of https://github.com/github/gitignore: Command ['git', 'ls-remote', ...] returned non-zero exit status 128.` The note says the sync needs network access and fetches the section again, as decided.
- **The hand workaround of the ticket 07 note does not work for an upgrading repo.** Changing only `# (editable) more entries below` to `# Your own entries go below` makes the file differ from its lock hash, so bake reads it, finds the previous first line and exits 2 (`managed header missing on a file bake.lock manages`). With the first line also changed by hand, the offline sync exits 0 and the section keeps its commit. It worked for this repo in ticket 07 because its first line was already the new one. The note does not offer it.
- **`set_default("events", ...)`** on `cd.yml` with the new version: `ManagedContentError template bakelib.spaces.github_actions:cd.yml: there is no editable block 'events'`.

Not run here: an upgrade of a repo with `publish.yml` or with edits in `cd.yml` (their rows in the table come from the block name snapshots of the template suite), and the `after_test` refusal (tested in ticket 06, `test_an_after_test_step_that_ends_on_its_pin_is_refused_naming_the_steps_block`).

### The full check on the branch

With `VIRTUAL_ENV` set to this worktree's `.venv` (the shell had it pointing at the `mc-blocks` checkout):

- `bake mc sync`: `✓ managed content up to date`, exit 0. The twelve Managed files of this repo have the new first line and no `(editable)` comment; nothing to write.
- `bake lint --slow`: exit 0, `✓ lint  14 passed in 10.0s` (expired-migrations, pending-migrations, managed-content-drift, oxfmt, toml-sort-mise, toml-sort-pyproject, ruff-format, ruff-check, docs-check, ty, deptry, jactionlint, jactionlint-online, locked-pins).
- `bake test`: exit 0, `4870 passed, 1 skipped, 3 xfailed in 92.94s`, coverage 100% (10683 statements).
