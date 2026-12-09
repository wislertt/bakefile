# 01: PoC: every Template without `(editable)` comments, and one observed upgrade

Status: resolved

**What to build:** A proof, on branch `prototype/mc-blocks`, that everything bake ships can lose its `(editable)` comments with the layouts the spec names, and a record of what a maintainer sees on upgrade. This ticket produces findings, not production code: the later tickets build from its record. The verdicts in the spec about which blocks can merge came from reading code, and the last attempt at this (all comments removed with no other change) failed 41 of 59 template cases, so nothing here counts until it has run.

Try, per Template, the layout the spec decides: one `workflow_keys` block at the top of the seven workflows, jobs blocks at the top of `jobs:` and of each zerv section, a fixed `with:` for trivy, one merged block in `oxfmt.config.ts` first, and one plain comment line in `.gitignore` and before the last block of `.pre-commit-config.yaml`. Where the spec leaves the choice open (steps blocks, `gitleaks_env` with `gitleaks_steps`, `extends` with `repo` in `renovate.json5`, the wording of the two plain lines, the legend wording), pick what works and write down why.

Then run one real upgrade: a temp repo synced with the current release layout, with edits in blocks that will merge or move, upgraded to the PoC layout with the previous first line no longer read.

Record the findings under `## Answer` in this ticket.

**Blocked by:** None (can start immediately)

**Status:** resolved

- [x] All 59 template cases load, render, read edits back, and are unchanged by a second sync (42 cases exist on this branch, not 59: see the answer)
- [x] Every rendered case passes oxfmt, and every workflow passes jactionlint
- [x] No rendered case, generated git hook entry or generated zerv section contains an `(editable)` comment
- [x] A company Space that fills the `jobs` Template hook of the security workflow still renders
- [x] The answer lists, per Template, the layout that works, and names every block that is merged, renamed or moved
- [x] The answer gives the wording of the two plain comment lines, and confirms the gitignore stack section is still found
- [x] The answer records the upgrade run: the commands, bake's output, what was dropped, and the shortest sequence that leaves the repo clean
- [x] If the upgrade needs more than one documented command, that is raised with the developer before any later ticket writes the upgrade note (it does: see "For the developer" in the answer)
- [x] The prototype branch holds the work (on `prototype/mc-blocks-poc`); nothing lands on `mc-blocks` from this ticket except its answer

## Answer

Recorded on 2026-12-09. Everything below was run unless it says "not run".

### Where the work is

- PoC: branch `prototype/mc-blocks-poc`, cut from `prototype/mc-blocks` at `ae1dfdb6`. Commit `55e5ac76` ("chore(prototype): PoC of every template without (editable) comments") holds every layout and the regenerated `.expected` files; commit `6d21a68a` (the tip) adds two test cases. The developer's own `prototype/mc-blocks` worktree holds uncommitted work, so the PoC went to its own branch. Read the layouts with `git show 55e5ac76 -- src/`.
- The PoC is not production code. 103 unit tests outside the template suite still expect the old layout and fail on that commit: 38 in `tests/unit/bakelib/spaces/base/test_managed_content.py`, 62 in `tests/unit/bakelib/spaces/github_actions/test_zerv_flow.py`, 3 in `tests/unit/bakelib/spaces/git_hooks/test_pre_commit_config.py`. Tickets 05 to 08 own them.
- Tools: oxfmt 0.81.0, jactionlint 2.7.1, Python 3.15.2.

### The count is 42 cases, not 59

The template suite on this branch has 42 cases (`pytest --collect-only`: 42 per parametrised test, 36 of them workflows). 59 is the count on branch `factory`, where ticket 16 of the steering-files effort ran. Nothing here ran against 59 cases. The checkbox is ticked for the 42 that exist on `mc-blocks`.

### What passed

- `uv run pytest tests/unit/bakelib/managed_content/test_templates.py`: 166 passed. All 42 cases render to their regenerated `.expected` file, match their block name snapshot, have no trailing whitespace, pass `oxfmt --check` (the cases whose suffix bake formats), read back to their defaults and are unchanged by a second sync. All 36 workflow cases pass `jactionlint --profile pedantic --strict-exit`.
- `tests/unit/bakelib/managed_content/test_poc_filled_blocks.py` (new, prototype): 94 passed. For each of the 42 cases plus three of its own (a company Space, and a zerv `ci.yml` and `cd.yml`), it puts an edit in every block on its own lines (`workflow_keys`, every `jobs`, section, `_steps`, `_options`, `repo`, `extends`, `exclude`, `trivy_scan_with`, `gitleaks_env`), syncs, and checks: the file is unchanged, `bake.lock` holds exactly the edits, oxfmt and jactionlint pass on the filled file, a second sync changes nothing, and `bake mc lock` with no lock reads the same edits back from the file alone. The suite itself only checks defaults, so this is the proof that edits read back.
- No `(editable)` anywhere: `grep -rn "(editable)" src` finds nothing, no `.expected` file contains it, and `test_no_rendered_case_has_an_editable_comment` passes for the 45 cases. The generated git hook entries (`pre-commit-config.yaml@DvcPreCommitSpace`, `@PreCommitSpace`) and the generated zerv sections (every `ci.yml` and `cd.yml` case) are among them.
- Company Space: `CompanySecuritySpace` in the PoC test inserts at all three hooks of the security workflow (`jobs`, `trivy_scan_with`, `gitleaks_env`), with a pin block inside the inserted job. It renders, passes oxfmt and jactionlint, reads back and is stable, with defaults and with every block filled.
- `.releaserc.mjs` and `.gitignore` are not checked by oxfmt, in the suite or in `bake lint`: `mjs` is not in `OXFMT_SUFFIXES`. `oxfmt --check .releaserc.mjs` fails on the release layout too (the `types` line is 108 wide), so this is not from this work.

### Layout per Template

Blank lines matter in every layout below: a block that can end the file must have no blank line before it, or the file ends in a blank line and oxfmt rewrites it.

**The seven workflows, `workflow_keys`.** One block directly above `jobs:` (or above `defaults:`), holding the keys that were three blocks. Merged: `events`, `permissions`, `concurrency` into `workflow_keys`; those three names are gone.

- `ci.yml`, `cd.yml`, `semantic-pull-request.yml`: `name: x`, blank line, then the block with `on:` and its triggers, blank, `permissions:`, blank, `concurrency:`. Then a fixed blank line and `jobs:`.
- `security.yml`: the same, with no blank line between `name: security` and the block, as before.
- `lint.yml`, `test.yml`, `publish.yml`: `on:` with `workflow_call:` stays fixed (and keeps the `workflow_call` hook). The block holds `permissions:` only by default, since `concurrency` was empty. Then a fixed blank line and `defaults:`.
- `cd.yml` keeps `{{ bakefile.release_branch }}` inside the block's default, which the engine allows.
- The rendered defaults are the same keys and values as before, minus the three comment lines.

**Jobs blocks.** `jobs` keeps its name and moves from the end of the file to the line under `jobs:` in `lint.yml`, `test.yml`, `publish.yml`, `semantic-pull-request.yml` and `security.yml`, directly followed by the first job with no blank line. A fixed blank line after the block does not work: oxfmt removes a blank line between `jobs:` and its first job (run: `jobs:\n\n    lint:` fails `oxfmt --check`).

**Zerv sections (`_render_sections` in `zerv_flow.py`).** Each section is banner, block, then the declared jobs separated by one blank line; sections are joined by one blank line. The block (`versioning`, `checks`, `deploy_with_env`, `deploy_without_env`, `extra`) keeps its name and moves from the section's end to directly under the banner. `MORE_JOBS` is gone. Jobs no longer end in a blank line, so the last section ends the file cleanly. A shown section with no jobs is an existing case (`extra` in `ZervFlowStepsSpace`: banner, then the end of the file). A section whose last job ends on a pinned `uses:` is `PinLastJobSpace` in the PoC test: in `ci.yml` followed by a shown empty section, in `cd.yml` as the last line of the file. Both render, pass oxfmt and jactionlint, read back and keep edits.

**Steps blocks.** All keep their name and stay last in their job, with the comment and the blank line above removed:

- `lint_steps`, `test_steps`: directly under the `after_test` hook, which sits directly under the last fixed step (`run: bake lint --all-tiers`, `run: bake test`). This needs one code change, in `shared_ci._fill`: a step inserted at `after_test` now gets its blank line above it instead of below it, because that phase can end the file.
- `publish_steps`, `semantic_pull_request_steps`: directly under the job's last fixed line.
- `trivy_scan_steps`: see trivy below. A fixed blank line and `gitleaks:` follow it.
- `gitleaks_steps`: see gitleaks below. It ends the file.
- Choice: block after the `after_test` hook, not before it. Why: the repo's steps keep running after the Space's steps (codecov, sonarqube), and "every job ends its steps in a catch-all" stays true. Cost, run and confirmed: a CI step at `after_test` whose last line is its pinned `uses:` is refused when the Template loads ("editable block 'test_steps' needs fixed text that is not blank between it and the editable block ... before it"), where the old comment line used to separate them. No shipped step ends that way (codecov ends in `with:`, sonarqube in `env:`). The other order (block above the hook) has fixed text on both sides for any step, but runs repo steps before the Space's; not run.
- A repo that adds steps starts its content with a blank line if it wants one; the filled test does this and oxfmt accepts it.

**Trivy (`security.yml`).** `with:` is fixed and `trivy_scan_with` holds only the inputs, hook inside, as the spec says. To put fixed text between `trivy_scan_with` and `trivy_scan_steps`, the step's keys are reordered: `- uses: aquasecurity/trivy-action@<pin>`, `with:`, the block, then `name: run-trivy-scan` as the step's last line, then `trivy_scan_steps`. Why: the two blocks are otherwise separated only by blank text, every other line of the step is a capture or belongs before the inputs, and `name:` is the one key that can move with no change in behaviour. jactionlint pedantic accepts it. It reads oddly (name last); the alternatives are a fixed extra key such as `id:` or a renamed, merged block; not run.

**Gitleaks (`security.yml`).** Separated by fixed text, not merged. `gitleaks_env` moves above the fixed `GITHUB_TOKEN` line: `env:`, the block (hook inside), `GITHUB_TOKEN: ${{ secrets.GITHUB_TOKEN }}`, then `gitleaks_steps`. Why: both names stay, stored edits of both carry over (run in the upgrade below), and a merged block would mix env entries and steps at two indentations.

**The `jobs` hook of `security.yml`.** Moved with the block: `jobs:`, the `jobs` block, the hook, then `trivy-scan:`. Why: a company insert written for the old layout (job text ending in a blank line, as the docs example does) still renders clean in front of `trivy-scan`. At the end of the file the same insert would leave a blank last line (from the layout, not run). The company case's inserted job ends on a pinned `uses:` and a blank line, and reads back.

**`oxfmt-config.ts`.** One merged block, as the spec asked to try first, and it works. The block is `repo`, default `    ignorePatterns: [],`, between `printWidth: 105,` and `}`. Merged: `ignore` into `repo`; `ignore` is gone. oxfmt accepts the default and a filled block (`ignorePatterns: ["**/managed/"],` plus another option). Why `repo` and not a new name: a stored `repo` edit from the old layout replaces the default, so the `ignorePatterns: [],` line disappears from that repo's file, which changes nothing for oxfmt. The filled test writes the list on one line; a list spread over lines was not run.

**`renovate.json5`.** Separated by fixed text, not merged: the `extends` block first, then `$schema: ...` as the fixed line between, then `repo`. Both names stay and nothing is dropped on upgrade (run). Why not merged: the first PoC attempt merged `extends` into `repo` (default `extends: ["config:recommended"],`), and in a first upgrade run the file came out with no `extends:` line at all, because the stored `repo` edit replaced the whole default. The only note was the one for the stored `extends` edit, so a repo that had edited `repo` alone would lose its presets with no note (that last case follows from the same run, it was not run on its own). Moved: the `$schema` line, from first to second key.

**`releaserc.mjs`.** The comment line is removed, nothing else. `repo` sits between `],` and `}`.

**`.pre-commit-config.yaml`.** Every comment is removed except the last, which becomes the plain line. `exclude` follows the first line; each `<hook>_options` block sits between its hook's last fixed line and the next hook; the generated entries (`_hook_text` in `pre_commit.py`) end in `stages: [...]` and their block, with no comment. No block is renamed or moved.

**`.gitignore`.** The comment becomes the plain line; `utils/gitignore.py` finds the cached stack section by it (`_EDITABLE`), and `_EDITABLE_UNLABELLED` is gone. `repo` stays last, so lines another tool appends still land in it (the filled test writes a line there).

**Every block merged, renamed or moved, in one list:**

| File                                                 | Block                                  | What happened                               | Stored edit on upgrade     |
| ---------------------------------------------------- | -------------------------------------- | ------------------------------------------- | -------------------------- |
| ci, cd, security, semantic-pull-request              | `events`, `permissions`, `concurrency` | merged into `workflow_keys`                 | dropped with the note      |
| lint, test, publish                                  | `permissions`, `concurrency`           | merged into `workflow_keys`                 | dropped with the note      |
| lint, test, publish, semantic-pull-request, security | `jobs`                                 | moved to the top of `jobs:`                 | kept                       |
| ci, cd                                               | the five section blocks                | moved to the top of their section           | kept                       |
| security                                             | `trivy_scan_with`                      | same name, no longer holds the `with:` line | kept, and wrong: see below |
| security                                             | `gitleaks_env`                         | moved above `GITHUB_TOKEN`                  | kept                       |
| oxfmt.config.ts                                      | `ignore`                               | merged into `repo`                          | dropped with the note      |
| renovate.json5                                       | `extends`, `repo`                      | `$schema` line moved between them           | kept                       |

Steps blocks, option blocks, pins, `exclude` and the `repo` blocks of `.gitignore`, `.releaserc.mjs` and `.pre-commit-config.yaml` keep their name and place.

### The two plain comment lines

- `.gitignore`: `# Your own entries go below`
- `.pre-commit-config.yaml`: `          # your own hooks, or more repos, go below` (ten spaces, the column of the local hooks)

Why this wording: it says what the lines below are for without the word "editable", and neither text is a line of the github/gitignore templates in the snapshot. The gitignore stack section is still found by the new line: after the upgrade, `bake mc sync` with the network blocked printed `managed content up to date`, and the section kept its commit.

### Legend wording

Not run: the drawn view exists only as uncommitted work in the developer's prototype worktree. Nothing found here asks for a change, so keep the spec's wording: "9 parts are yours to edit, each named in < >: the lines between ┌ and └, and the text inside [ ]. Bake owns every other line and restores it." Two things for ticket 02 to settle when it runs: the singular ("1 part is yours to edit"), and "restores it", since `bake mc sync` refuses an edit outside a block with exit 2 and only `--force` restores the line (from the docs and the engine code, not run here).

### The upgrade run

Setup: a temp git repo, a uv project with `bakefile[lib]==0.0.99` from PyPI (the current release, same commit as `main`) in its dev group, and a `bakefile.py` whose bakebook is `ZervFlowGitHubActionsSpace, SecurityGitHubActionsSpace, RenovateSpace, PythonSpace, PreCommitSpace` with `bake_manage_content = True` and `zerv_flow = ZERV_FLOW`. That gives eleven Managed files.

1. `uv sync`, then `uv run bake mc sync` with 0.0.99: eleven files written, first line `managed by bakefile; edit only the parts marked "editable"`.
2. Hand edits in the old layout: in `ci.yml` the blocks `events`, `permissions`, `concurrency` and a job in `checks`; in `lint.yml` a filled `concurrency`, a step in `lint_steps`, a job in `jobs`, and `lint_timeout` 45; in `security.yml` `exit-code: "0"` in `trivy_scan_with`, a line in `gitleaks_env`, a step in `gitleaks_steps`, a job in `jobs`; in `oxfmt.config.ts` a pattern in `ignore` and an option in `repo`; in `renovate.json5` both `extends` and `repo`; a line in `.gitignore`; `check_yaml_options`, `lint_options` and a hook in `repo` of `.pre-commit-config.yaml`.
3. `uv run bake mc sync` with 0.0.99: `bake.lock: written`, `managed content up to date`. The lock is now current. Committed.
4. The dev group now points at the PoC checkout (`bakefile[lib] @ file://<checkout>`), `uv sync --reinstall-package bakefile`. In the PoC the previous first line is no longer read (`Template.with_header` returns the text as is).
5. `uv run bake mc sync`, exit 0:

```text
! .github/workflows/ci.yml: editable block 'concurrency' is no longer in the template, its content is dropped (git diff shows it)
! .github/workflows/ci.yml: editable block 'events' is no longer in the template, its content is dropped (git diff shows it)
! .github/workflows/ci.yml: editable block 'permissions' is no longer in the template, its content is dropped (git diff shows it)
! .github/workflows/lint.yml: editable block 'concurrency' is no longer in the template, its content is dropped (git diff shows it)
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

**What was dropped:** exactly the five stored edits the notes name, and `git diff` shows each as removed lines (`labeled`, `pull-requests: read`, `cancel-in-progress: false`, the `concurrency:` of lint, the `"**/managed/"` pattern). Those files went back to their defaults.

**What was kept:** every other edit, in its new place: the jobs at the top of `jobs:` and of the Checks section, the steps, `lint_timeout`, `gitleaks_env` above `GITHUB_TOKEN`, both renovate blocks, the oxfmt option, the gitignore line, the pre-commit options and hook. A moved job has no blank line after it, since the old block ended the file; oxfmt accepts that.

**What was wrong:** `security.yml` came out with `with:` twice, because the stored `trivy_scan_with` edit still starts with its own `with:` line and the block kept its name. No note. `oxfmt --check` passed; jactionlint failed:

```text
.github/workflows/security.yml:34:20: "with" section should not be empty. please remove this section if it's unnecessary [workflow-syntax]
.github/workflows/security.yml:35:15: key "with" is duplicated in element of "steps" section. previously defined at line 34, column 15 [duplicate-key]
```

Deleting the second `with:` line by hand (it is inside the block, so bake accepts it) fixed it: `bake mc sync` then printed `bake.lock: written` and `managed content up to date`.

6. After that hand fix: `oxfmt --check` on the yaml, json5 and ts files exit 0; jactionlint pedantic exit 0; a second `bake mc sync` prints `managed content up to date`; no `(editable)` in any file. `bake lint` in the temp repo: `managed-content-drift`, `oxfmt` and `jactionlint` pass. Its `deptry` step fails on the temp project itself (`bakelib` only in the dev group), which is not about Managed files.

**Other runs on copies of the step 3 repo:**

- `bake lint` after the upgrade and before any sync: `managed-content-drift` exit 1, one line per file (`drift, differs from what its Spaces write now`) and `run \`bake mc sync\` to update managed content`.
- A lock that is not current (one edit made after step 3, `semantic_pull_request_timeout` 5 to 7, then the upgrade): `bake mc sync` exits 2 with `✗ .github/workflows/semantic-pull-request.yml: managed header missing on a file bake.lock manages; run \`bake mc sync --force\` to overwrite it (git diff shows what is dropped)`and`✗ nothing written`. `bake mc lock`with the new version prints nothing, exits 0 and does not help.`bake mc sync --force`then writes all files and drops that edit with no note (the file shows`timeout-minutes: 5`). This is the cost of the hard cut off: the error names a missing header, not an upgrade.
- Network blocked (`https_proxy` to a dead port, `uv run --offline`) on the upgrade sync: exit 2, `✗ could not read the latest commit of https://github.com/github/gitignore: Command ['git', 'ls-remote', ...] returned non-zero exit status 128.` The old `.gitignore` has the old comment line, so the stack section is not found and bake fetches it again from the latest upstream `main`. In the online run the upstream commit was the same as at step 1, minutes earlier, so the section did not change; in a real repo it would move to the newest upstream text.
- Experiment, not committed: with `_EDITABLE` in `utils/gitignore.py` set to the banner both layouts have (`\n# Lines from bakefile.py; to change them, override _get_gitignore_lines()\n`), the same upgrade sync with the network blocked exits 0 and keeps the section at its commit, and the template suite and the gitignore tests pass. The plain line is then only fixed text for the engine.

**Shortest sequence that leaves the repo clean:**

1. Before upgrading, with the installed version: `bake lint` or `bake mc lock`, so `bake.lock` is current.
2. Upgrade bakelib.
3. `bake mc sync` (with network access, for `.gitignore`).
4. Only if `trivy_scan_with` was edited: delete the doubled `with:` line in `.github/workflows/security.yml`, then `bake mc sync`.
5. Reapply by hand, inside `workflow_keys` and the `repo` block of `oxfmt.config.ts`, the edits the notes named, from `git diff`.

`bake update` is documented to lock before it upgrades and to sync after; not run here.

### For the developer: more than one command

The upgrade is one documented command (`bake mc sync`) only for a repo whose lock is current and whose `trivy_scan_with` is untouched. Two cases need more, so this goes back to the developer before ticket 09 writes the note:

1. **`trivy_scan_with`** keeps its name while its content loses the `with:` line, so an edited block writes a broken workflow with no note, and the maintainer must fix it by hand. A new name (for example `trivy_scan_inputs`, with the hook renamed too or kept) would turn this into one more dropped-content note. The spec fixes the name, so the PoC kept it.
2. **A lock that is not current** makes the first sync exit 2 with a message about a missing header, and `--force` drops the edits the lock never saw. Step 1 of the sequence avoids it, which makes the sequence two commands around the upgrade.

Two smaller points for tickets 07 and 09: the upgrade sync needs the network and refetches the github/gitignore section unless the section is found by the banner line (experiment above); and the `after_test` limit on a step that ends on its pin.
