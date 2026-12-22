# Deploy events: the recording redesign

Status: needs-triage

Written on 2026-12-21 from the maintainer's review of wislertt/bakefile#259 (the DORA pull request into `beta/2/dora`): its comments 1 to 3 and the decisions of 2026-12-21 on how deploy events are recorded. It changes parts of [`spec.md`](spec.md), which stays the spec of everything it does not name; each superseded section there points here. The maintainer answered its open questions the same day (decisions 16 to 26) and Q-E on 2026-12-21 (decision 27). Tickets 14 to 19 in `issues/` build it on `beta/2/dora-redesign`, cut from `beta/2/dora`, which merges into `beta/2/dora` by pull request after the maintainer's review.

## Problem Statement

The first build of deploy events works only in GitHub Actions, through a second workflow, and it shapes a repo's bakebook in ways that do not fit how deploys really run:

- A deploy from a laptop, or from another CI, records nothing, so a repo that ever deploys outside GitHub Actions has gaps in its DORA figures. A deploy job uploads an artifact and `record-deploy-events.yml` commits it on `workflow_run`, a trigger every security scanner flags and that runs only once its file is on the default branch.
- `DeployEventsSpace` builds on the deployable base, so a monorepo root that lists it for the report and the PR check also gets `deploy`, `check-deploy`, `destroy`, the build commands and `check-deploy-units`, which fails at a root.
- `bake deploy-report` always prunes, so reading a past month locally writes to the storage branch. It also skips a file it cannot parse on every run and never deletes it, and it keeps files at paths no current writer uses.
- A check run on its own (`bake check-deploy -n --include <check>`) pairs with no deploy, since the report pairs a check with a deploy of the same workflow run, and a check that covers several units (a root smoke test) has no way to record.
- `test.yml` runs one OS and one Python on a pull request into an integration branch (commit 82cc9faa), which the maintainer never asked for.

## Solution

- `bake test`'s CI keeps its full matrix on every pull request (comment 1).
- Two Spaces replace `DeployEventsSpace` (comment 2): `RootDeployEventsSpace`, the repo side, with no deploy base, and `UnitDeployEventsSpace`, the deployable side. A monorepo root lists the first, each SubBakebook the second, and a standalone repo both.
- `bake deploy` and `bake check-deploy` push their own event to the storage branch with git, in GitHub Actions, in any other CI and locally. The event says where it ran (`source`: `github-actions`, `ci` or `local`), read from the environment at run time. A local deploy counts, marked local. A deploy from a dirty tree counts too, marked dirty with its base commit, and is left out of lead time. An event that fails to push waits in the clone and goes out with the next one; in CI it is lost with a warning. `bake record-deploy-events`, its workflow and the event artifact go.
- A check run records one event naming the checks that ran and those that failed. A check run on its own keeps its record step. The root gets a stepped `check-deploy` whose steps cover some or all units, and it records one event per unit covered.
- `bake deploy-report` is read-only unless given `--prune`, which the scheduled run passes. `--prune` deletes old files from `deploys/`: old events, and every old file that is not a readable event at its own canonical path, except a file of a newer schema and an event of the old `deploys/<env>/` layout, which goes only by age (decision 3). The report pairs a check with the latest deploy of its version, unit and Env at or before the check, and shows deploy counts by source.
- A bakefile test fails when a generated job that deploys or holds a write permission lacks the own-repo gate, so a fork's pull request never deploys or writes.

## User Stories

1. As a maintainer, I want CI to test every OS and Python on every pull request, an integration branch's included, so that CI stays the same gate whatever the base.
2. As a maintainer of a monorepo, I want the root to list only the repo-side Space, so that it gets the report and the PR check without a deploy command it cannot run.
3. As a maintainer of a monorepo, I want each SubBakebook to list only the unit-side Space, so that it records its own deploys and checks.
4. As a maintainer of a standalone repo, I want to list both Spaces in one bakebook, so that one repo is one bakebook as today.
5. As a developer deploying from my machine, I want the deploy recorded and marked local, so that DORA counts every deploy my users see.
6. As a maintainer using a CI other than GitHub Actions, I want deploys there recorded the same way, so that the figures do not depend on where a deploy ran.
7. As a maintainer, I want an event's `source` read from where it ran, not from which Spaces my bakebook lists, so that one bakebook records correctly in every place.
8. As a developer deploying uncommitted work, I want the deploy counted and marked dirty with its base commit, so that frequency stays true and lead time is not computed from a commit that does not hold the change.
9. As a developer whose push failed (offline, a credential prompt), I want the event kept in my clone and pushed by my next deploy or check, so that a network blip loses nothing.
10. As a maintainer, I want a CI push failure to warn and never turn a deploy red, so that bookkeeping never blocks a release.
11. As a maintainer, I want no second workflow, artifact or `workflow_run` trigger, so that recording is one step of the deploy and nothing waits for a file on the default branch.
12. As a maintainer whose failed deploy can still reach users (a partial apply), I want to set that per unit, so that such a failure counts as a deployed release that failed.
13. As a maintainer, I want to run one check on its own with `bake check-deploy -n --include <check>` and have the run recorded with the checks it ran, so that a check outside the deploy job still counts.
14. As a maintainer, I want any failed check to fail its deploy, so that one red check is a change failure whatever the others say.
15. As a maintainer of a monorepo, I want a root check that covers every unit by default, or a named set, so that a smoke test of the whole system fails each unit it covers.
16. As a maintainer, I want `bake deploy-report` to write nothing unless I pass `--prune`, so that reading a month is safe from my machine.
17. As a maintainer, I want the pruning report to delete event files that no longer read or sit at a wrong path, so that bad data does not warn forever.
18. As a maintainer, I want an older bake never to delete events a newer bake wrote, so that mixed versions across clones and CI lose nothing.
19. As a maintainer, I want the cleanup confined to `deploys/` and listed in the report, so that other data on the storage branch stays safe and I can see what went.
20. As a maintainer, I want the report to pair a check with its deploy by version, unit and Env, so that a check run later or elsewhere still counts against the right deploy.
21. As a maintainer, I want dirty deploys counted in frequency, left out of lead time, and their count shown, so that I see how many there were.
22. As a maintainer, I want a test to fail when a generated deploying or writing job can run for a fork's pull request, so that the fork rule cannot silently break.
23. As a maintainer, I want the report to count deploys by source, so that I see how many ran locally or in another CI.

## Changes to `spec.md`

Each line names the part of `spec.md` this spec replaces; the rest of `spec.md` stands.

- Decision 1, "Opt-in" and the `DeployEventsSpace` name in "Accepted names": two Spaces (comment 2, ticket 15).
- Solution bullets 2, 3 and 5, user stories 7, 23 and 29: events recorded everywhere and pushed by the command itself; the report prunes only with `--prune`.
- "Event capture": the record step no longer skips off GitHub Actions, writes no `deploy-events/` workspace file, and pushes (ticket 16). The rest (phases, `settle`, wrapping, versions, production) stands.
- "Workflow wiring": the upload step and `record-deploy-events.yml` go; each recording deploy job holds `contents: write` (ticket 16). `deploy-report.yml` passes `--prune` (ticket 18).
- "Report": its first bullet (always prunes) and the "Ticket 06 as built" pairing by workflow run (ticket 18).
- "Threat model": replaced by the one below.
- "Further Notes", the workflow_run follow-up and the GitLab note: a non-GitHub CI needs no record job; a context of its own stays optional (ticket 16).
- `docs/adr/0028-deploy-events-on-an-orphan-storage-branch.md` rejected "Push from each deploy job"; Q1 a chooses it. Ticket 16 amends the ADR (the orphan branch stands; the writer changes).

## Decisions (maintainer, 2026-12-21)

1. **Comment 1: the full test matrix.** "The PR to an integration branch need not pass all CI" means the COO need not wait for every check there; CI itself still tests everything. Revert the lighter matrix of commit 82cc9faa.
2. **Comment 2: `RootDeployEventsSpace` and `UnitDeployEventsSpace`** (Q1 a). The repo side holds `deploy-report`, `check-regressed-in`, the unit list and the report settings, with no deploy base; the unit side holds the capture and `check-deploy-units`. Every doc or flow line that says "when the bakebook lists `DeployEventsSpace`" moves to the repo-side class.
3. **Comment 3: `deploy-report` owns `deploys/`.** Its prune also deletes a file under `deploys/` whose path is not the canonical path built from its own content and a file that cannot become an event. Amended on 2026-12-22: an event of the old `deploys/<env>/` layout, stored before the unit, is read as unit `default` and deleted only by age, like any event; the same event stored in both layouts counts once, and the old copy is a stray. Amended again on 2026-12-22: prune never deletes a file younger than `deploy_events_keep_days`, whatever kind of stray it is. An event's age is its content time. A stray's age is the time of the commit that last added it to the storage branch, a merge commit included, and nothing else: times in its content or name play no part. A stray whose adding time is unknown, as when the storage branch's own history is cut in the clone, is kept. A file whose `schema` this bake cannot read (a higher integer, or any other value such as `2.0` or `"2"`) counts as newer: skipped with a warning, never deleted. Only `deploys/`. The report lists what it deleted; the branch's history keeps the files.
4. **Q1 a: the command pushes its own event**, locally and in GitHub CI. The deploy job gets `contents: write`; rulesets protect `main` and the tags. `record-deploy-events` and its workflow go.
5. **Q2: a local deploy counts**, marked local.
6. **Q3: `deploy-report` deletes only with `--prune`**; the scheduled run passes it.
7. **Q5: a dirty deploy** records `dirty: true` and its base commit, counts as a deploy, and is left out of lead time.
8. **Q6: a fork's pull request writes nothing** (bakefile principle "A fork's pull request writes nothing", 2026-12-21). A test enforces the own-repo gate on every deploying or writing job.
9. **`source` is detected at run time** from the environment (GitHub Actions, another CI, local), not from which Spaces the bakebook lists. A unit bakebook records the same way in any CI or locally.
10. **Push failure**: the event waits in `.git/bake/deploy-events/` (never tracked) and the next deploy or check in that clone pushes it. In CI it warns and is lost.
11. **No `deploy-failed` kind.** A per-unit setting, `deploy_failure_reaches_users` (default `False`): when on, a failed `deploy` phase records `deployed` then `check-failed` for the new version. A failed `settle` already records `check-failed`.
12. **A Terraform unit deploys through `bake deploy`**, a concept only: no change in any other repo now. A whole stack applied together is one unit; modules applied separately are one unit each.
13. **Separate checks** run as `bake check-deploy -n --include <check>`; the record step is always kept. Check events carry a `check` name. Any failed check fails the deploy.
14. **Pairing**: the report pairs a check with its deploy by version, unit and Env, not by workflow run (decision 24 settles several deploys of one version).
15. **Root checks**: the root may declare checks with `units: set[str] | None`, `None` (the default) meaning every unit. A failure records one `check-failed` per covered unit, paired to that unit's latest deployed version; a pass records `check-passed` for each.

## Decisions (maintainer, 2026-12-21): answers to the open questions

16. **Q-A: `DeployEventsSpace` goes**, with no alias: DORA is unreleased.
17. **Q-B: the schema stays 1.** The cleanup ships in the same release as the new fields, and no released bake has the cleanup, so no bake can delete them. A dirty deploy's base commit is its `sha`; `dirty: true` marks it.
18. **Q-C: one event per `check-deploy` run**, naming the checks that ran and those that failed; it is `check-failed` when any failed. Recovery from a failed check ends at the next passing check run that covers the failed checks, or at the next deploy of that unit and Env.
19. **Q-D: the root gets a stepped `check-deploy`.** Each step declares `units: set[str] | None` (`None` is every unit). The Env comes from `ENV`, as for units; on a MetaBakebook it comes from the variable its `env_var_name` names, `ENV` by default (`_selected_env`). A run records one event per covered unit, paired to that unit's latest deploy to that Env.
20. **Q-F: the report shows deploy counts by source.** The branch does not matter: a local deploy counts like any other, marked local.
21. **Q-G: `security.yml`'s `push` trigger ignores the storage branch.** Reversed on 2026-12-21: the storage branch is an orphan holding no workflow file, and GitHub runs a push's workflows from the pushed commit, so no workflow runs on its pushes and the filter is gone.
22. **Q-H: a local event's fields**: `repo` from the `origin` remote's URL (owner/name), `ref` the current branch's ref, `from_pull_request` false, `run_id` a generated UUID; the `run_id` check accepts a UUID.
23. **Q-J: both stay removed**: the `test_os_axis` block and the lighter-matrix recipe, since the lighter matrix was a principle mismatch. Done in ticket 14.
24. **Q-I: a check pairs with the latest deploy** of its version, unit and Env at or before the check's time.
25. **Q-K: ticket 15 answers it** in its Further Notes.
26. **ADR 0028: the maintainer chose the direct push**; ticket 16 amends the ADR.
27. **Q-E a: bake's GitHub settings management creates the rulesets.** `GitHubSettingsSpace` declares two rulesets in `.github/settings.yml` when the bakebook records deploy events (`_records_deploy_events()`): one on the default branch (no deletion, no force push, changes only through a pull request) and one on the final release tags `v*.*.*` and `*@v*.*.*`, pre-release tags such as `v1.2.3-rc.1` excluded (no deletion, no update), each with the repository admin role as bypass actor. A deploy job's `GITHUB_TOKEN` can then push the storage branch but not move the default branch or a release tag. A new release tag can still be created, so semantic-release keeps working, a re-run pre-release job can move its pre-release tag, and the moving prefix tags (`v2`, `v2.3`) match neither pattern. Built in ticket 16. Changed on 2026-12-21: `.github/settings.yml` always holds a `rulesets:` section, with bake's declared rulesets followed by an editable `rulesets` block for the repo's own, as for `labels:`; a name written in the block that bake also declares fails the sync, and a `rulesets` key in the `repo` block fails it whether or not bake declares rulesets, so the file holds the key once. With nothing declared and an empty block the section is YAML null, which the Settings app skips (its `Diffable.sync` runs only `if (this.entries)`), so existing rulesets stay; `rulesets: []` would delete them all. `GitHubSettingsSpace` also declares `delete_branch_on_merge: true`, so every repo bake manages gets it. Changed again on 2026-12-21, in the review of wislertt/bakefile#272: `SquashMergeGitHubSettingsSpace` is renamed to `ZervFlowGitHubSettingsSpace`, with no alias. A Space named for a tool (`GitHubSettingsSpace`) holds what nearly every repo wants, including the security a feature it enables needs (these rulesets, `delete_branch_on_merge: true`); an opinion tied to one way of working lives in a Space named for that way of working (the squash-merge set the zerv flow relies on).

## Implementation Decisions

### The two Spaces (ticket 15)

- `DeployEventsSpace` goes, with no alias (decision 16).
- `UnitDeployEventsSpace` is today's capture Space (`_DeployEventCaptureSpace`) plus `check-deploy-units` and `deploy_failure_reaches_users`. It checks its own units (`_get_own_deploy_units()` or its `_get_deploy_unit()` override), not the repo's.
- `RootDeployEventsSpace` holds `_get_deploy_units()`, the stepped root `check-deploy` from ticket 17, `check-regressed-in`, `deploy-report`, `deploy_events_keep_days`, `deploy_events_fix_window_days` and `_records_deploy_events()`, and keeps `SubDeployUnitsHook` among its bases so `MetaBakebook`'s override still wins. It reads `service_name` and `_get_flow_deploy_units()` without listing the deployable base.
- Both sides read `bake_data_branch`, the unit to push and the root to report.
- Root and Unit share the private base `_DeployUnitSpace`, which holds `service_name` and the own-units hook `_get_own_deploy_units()`.

### Recording (ticket 16)

- The record steps of `deploy` and `check-deploy` build the event as today, then write it to the storage branch through the storage helper, one commit per run of the command, together with any pending events of the clone. The helper's retry and its compare-and-swap stand, so several units deploying at once lose nothing.
- `source` comes from the environment: `github-actions` on GitHub Actions, `ci` when another CI is detected (bake's own `CI` setting), else `local`. The CI context still supplies run facts where it has them; with none, `run_id` is a generated UUID (the check on `run_id` accepts one), `repo` comes from the `origin` remote's URL as owner/name, `ref` is the current branch's ref, `from_pull_request` is false, and `run_url`, `run_attempt` and `event_name` stay empty (decision 22).
- A deploy from a tree with uncommitted changes to tracked files records `dirty: true`; its `sha` is the commit it sits on, its base commit (decision 17). It records no `range_start`, `fixes` or `changes`.
- An event whose `changes` would take it over 64 KiB (the cap a reader accepts) records no `range_start`, `fixes` or `changes`, so it keeps no lead time, and the step warns.
- The local push uses the user's git, remote and credentials, through the same helper and its checks. The CI push uses the credentials `actions/checkout` persisted, as the report does today.
- A push that fails locally moves the event to `.git/bake/deploy-events/` under the clone's common git dir, so every worktree of a clone shares it. The next record step in that clone pushes the pending events with its own and removes them once pushed. In CI the event is not kept: the step warns. Either way the deploy's exit code is unchanged.
- `deploy_failure_reaches_users`, on the unit side: when `True`, a failed `deploy` phase records `deployed`, then `check-failed`, for the version it tried, and the command still fails. When `False` (default), a failed `deploy` phase records nothing, as today.
- The new fields (`source`, `dirty`, and the check names from ticket 17) are optional, so events written before them still read. The schema stays 1 (decision 17); a later field that ships after the cleanup must raise it.
- The storage branch is an orphan holding only `deploys/` files and no workflow, so no workflow runs on its pushes, with the user's credentials or `GITHUB_TOKEN`; `security.yml` keeps no filter for it (decision 21).
- Removed: `bake record-deploy-events`, `record.py`'s refusals that exist only for it, `record-deploy-events.yml`, the `deploy-event-*` upload step and its artifact naming and the `deploy-events/` workspace folder. Each generated deploy job of an opted-in repo holds `contents: write` and keeps `fetch-depth: 0`.

### Check events (ticket 17)

- A `check-deploy` run records one event naming the checks that ran and those that failed, `check-failed` when any failed (decision 18). The writer proposes the fields `checks` and `failed_checks`, open to review. Under `bake check-deploy -n --include <check>` the record step stays in the run whatever `--no-tiers` drops; under `bake -n` it still records nothing.
- The root gets a stepped `check-deploy` on `RootDeployEventsSpace`; each step declares `units: set[str] | None`, `None` meaning every unit of `_get_deploy_units()` (decision 19). The Env comes from `ENV`, as for units. A run records one event per covered unit, each with that unit's latest `deployed` version in the Env, read from the storage branch, and naming only the steps that cover that unit.
- One event per run per unit keeps today's canonical file name: two runs differ by their `run_id`.

### Report (ticket 18)

- `bake deploy-report` writes nothing to the storage branch without `--prune`. `deploy-report.yml` passes `--prune`; it is the only job of that workflow with `contents: write`.
- `--prune` deletes, in one commit and only under `deploys/`, files older than `deploy_events_keep_days`: events, a file whose path is not the canonical path of its own content, and a file that does not parse as an event. A file whose `schema` this bake cannot read is skipped with a warning. The report lists each deleted path. An event of the old `deploys/<env>/` layout is read as unit `default` (decision 3).
- Today a check pairs with a deploy of the same (unit, Env, version, workflow run): `deploy_key()` in `report.py` includes `run_id`. It pairs with the latest deploy of its (unit, Env, version) at or before the check's time instead (decision 24), so a check from another run, another CI or a laptop counts. Deployment frequency still counts each (unit, Env, version, run) deploy once.
- A deploy is failed when any check run paired to it failed. Its recovery ends at the next passing check run that covers the failed checks, or at the next deploy of that unit and Env (decision 18).
- A dirty deploy counts in deployment frequency, change fail rate and rework; it is left out of lead time, and the "Left out of lead time" notes count it.
- A local deploy counts like any other, whatever its branch; the report shows deploy counts by source (decision 20).

### The fork rule (ticket 19)

- The test walks every generated workflow (each `.expected` snapshot the zerv flow renders) and fails naming the job when a job that runs `bake deploy`, or holds any `write` permission, carries no own-repo gate.
- `OWN_REPO` lives in `src/bakelib/spaces/base/steps.py` and today guards only the coverage and Sonar steps. As written it is false on `workflow_dispatch` and `schedule`, so applying it as is would stop cd's manual runs and the scheduled report; the gate the test asks for must pass every event that is not a pull request, and the ticket moves it where every flow reads it.

## Threat model

The deploy job now pushes, so this replaces the threat model of `spec.md` for the writer; its rules for the storage helper (trusted env and config, the target ref checks, the non-force push, credentials never in a URL) stand.

- **`contents: write` in the deploy job.** The job holding publish tokens now also holds a token that can push to any unprotected ref of the repo. That is what ADR 0028 avoided; Q1 a accepts it.
- **Rulesets on `main` and the tags** stop that token from moving `main` or a release tag. `GitHubSettingsSpace` declares them for a repo that records deploy events (decision 27), and the Settings app applies them once `.github/settings.yml` reaches the default branch. A repo without the app, or without `GitHubSettingsSpace`, gives every deploy job the power to push `main`. The app deletes every ruleset the file does not list, so a repo's own rulesets go in the file's `rulesets` block or are declared through `_get_github_rulesets()`.
- **Fork pull requests never deploy.** Every deploying or writing job carries the own-repo gate, and a test enforces it (ticket 19); a fork's run gets no write token anyway, and `pull_request_target` is never used.
- **A compromised dependency** in a deploy job, or a same-repo pull request's own code in a pre-release deploy job, can write anything to the storage branch: forge, rewrite or delete events, since a direct push replaces the record command's validation. The data is advisory and the branch's history keeps every version. It can also push any branch or tag no ruleset protects.
- **Local runs push with the user's git credentials**, so a local event is as trusted as the user. A push to the storage branch starts no workflow, as the orphan branch holds no workflow file (decision 21).

## Testing Decisions

- As in `spec.md`: external behaviour only (the commits that reach a local bare remote, the workflow text the flow renders, the report a command prints), each test in its own `tmp_path`, real git in integration tests under 10 seconds, every line covered by unit tests.
- Recording: a deploy and a check pushing to a local bare remote, locally (no CI env), under a faked GitHub Actions env and under `CI` alone; a refused push leaving the event pending and the next run pushing both; a dirty tree.
- The two Spaces: a root listing only `RootDeployEventsSpace` has no `deploy`, `destroy` or `check-deploy-units`, and no `check-deploy` until ticket 17 adds the stepped root one; a standalone bakebook listing both has every command.
- Prior art: `tests/unit/bakelib/spaces/deploy_events/` (`test_capture.py`, `test_report.py`), `tests/integration/fixtures/bakelib/test_data_branch.py`, and `tests/unit/bakelib/spaces/github_actions/test_zerv_flow.py` with its `.expected` snapshots.

## Out of Scope

- Ledger m of the COO's autonomy notes ("no full CI"), the other half of comment 1: it lives outside this repo.
- Changing another repo's deploys (a Terraform unit is a concept here).
- Checking at `deploy` that the rulesets are in force on GitHub: bake writes them, the Settings app applies them (decision 27).
- Migrating events: events of the old `deploys/<env>/` layout stay where they are, read as unit `default`; the cleanup deletes what does not read or sits at a wrong path, and the branch's history keeps it.

## Open questions

- **Field names.** `checks` and `failed_checks` (decision 18) are the writer's names, open to review. Ticket 17 built them under these names.

## Further Notes

- Ticket 15 as built: `RootDeployEventsSpace` (in `space.py`) builds on `BaseSpace` and `SubDeployUnitsHook`; `UnitDeployEventsSpace` (in `capture.py`) is the former `_DeployEventCaptureSpace` plus `check-deploy-units`. `record-deploy-events` sits on the root side until ticket 16 removes it. `deploy_failure_reaches_users` is left to ticket 16, since this ticket changes no recording.
- `_get_deploy_units()` on a root with no deployable base, which has no `_get_own_deploy_units()`, takes `service_name` as its own unit, else `default` (the unit the zerv flow gives such a root's Registry jobs), and only when the root deploys itself by the rule that stands (no SubBakebook units, a flow deploy section, or a `service_name`).
- `check-deploy-units` checks `_get_own_deploy_units()`, so a SubBakebook's zerv flow deploy sections no longer count toward it: they did before the split, through `_get_deploy_units()`.
- `_records_deploy_events()` is `True` on the root side only, so a bakebook listing only `UnitDeployEventsSpace` renders no deploy-events wiring and keeps `COMMIT_MESSAGES` as its squash message.
- Decision 25 (Q-K), does a stray `bake deploy` at a root with no deploy steps write a `deployed` event in CI today? Before the split, it depended on the root's bases (checked on 2026-12-21 at 23358446 by invoking `deploy` under a faked GitHub Actions env):
    - Yes, when the root also lists a stepped deployable Space (`BaseDeployableSpace`, or a stack Space such as `PythonLibSpace`): `record-event` was the only step of `deploy`, and it wrote a `deployed` event for the root's own unit (`default`, or its `service_name`) with no version, which the report counts as a deploy.
    - No, when `DeployEventsSpace` was the root's only deployable base, as in `class Root(GitHubActionsSpace, DeployEventsSpace, MetaBakebook)`: `deploy` came from the private deployable base, which adds no record step, so it printed "Nothing to run" and wrote nothing.
    - After the split, a root listing only `RootDeployEventsSpace` has no `deploy`, and a root that adds a stepped deployable Space without `UnitDeployEventsSpace` gets no record step, so a stray root deploy writes nothing. A bakebook listing both still records an empty deploy, as `test_a_deploy_with_no_steps_still_writes_deployed` pins.
- Ticket 16 as built, where it departs from "Recording" or is more specific:
    - One commit per `record-event` step, with the clone's pending events, not one per run of the command: with `deploy_failure_reaches_users`, `deployed` and `check-failed` are two pushes.
    - `source` is `github-actions` whenever `GITHUB_ACTIONS` is set, and its run facts come from `GitHubActionsContext` even when the bakebook lacks `GitHubActionsSpace`. With `CI` set and no CI context whose `is_ci` is true, the facts come from git as locally, with `source` `ci`; the old "no CI context records nothing" warning is gone.
    - Pending events are kept only for `source` `local`. A `ci` run with a refused push loses its event, as on GitHub Actions.
    - `repo` from `origin`'s URL is the whole path on a URL with a host (`group/sub/name` on GitLab), the last two parts on a local path. A detached `HEAD` or an `origin` with no URL records the event with `ref` or `repo` empty and warns. A UUID `run_id` must be lowercase.
    - `dirty` is read once, when the steps are built, with `core.fsmonitor` and every configured clean filter off, and not on a dry run. A failed `git status` records `dirty: true` and warns.
    - A `dry_run` deploy job holds no `contents: write`, since it records nothing. A reusable deploy workflow gets the grant from its caller.
    - The rulesets of decision 27 are `bake-default-branch` (`~DEFAULT_BRANCH`: deletion, non_fast_forward, pull_request with no review) and `bake-release-tags` (`refs/tags/v*.*.*` and `refs/tags/*@v*.*.*`, excluding the pre-release tags `refs/tags/v*.*.*-*` and `refs/tags/*@v*.*.*-*`: deletion, update; creation stays open for semantic-release, and a re-run pre-release job may force-push its tag). Both bypass the repo admin role. Not checked against the real Settings app.
    - `CiContext.trigger_problem()` and the `WORKFLOW_RUN_*` reading are gone with the record command; `from_pull_request(event_name)` gives the field, empty when the CI gave no event name.
    - `deploy-report` still prunes on every run until ticket 18.
- Ticket 17 as built, where it departs from "Check events" or is more specific:
    - The record step stays under `-n --include` through a new core flag, `Step(companion=True)`: a companion step is selected whenever a step it waits for is, and `--exclude` still drops it. It needs no tier on a tiered command and still runs after a `--fail-fast` stop. An init step refuses it.
    - `checks` and `failed_checks` are sorted tuples, empty by default, so older events read. A check that returns `Skip` is in neither, and a run where no check ran, every check excluded or skipped, records nothing.
    - The root's steps come from `_get_root_check_deploy_steps()`; `RootCheckStep` (exported from `bakelib`) carries `units`, and a plain `Step` covers every unit. A unit not in `_get_deploy_units()`, or `units=set()`, fails the command with exit code 2 before any step runs. The record step waits for every covering step.
    - `check-deploy` lives on `_DeployUnitSpace`, the shared deployable base, so a bakebook listing both Spaces keeps its deployable's `check-deploy` in any base order; only a root with no deployable base runs the root checks.
    - The Env is `ENV` (a MetaBakebook's `env_var_name`), else `default`, as decision 19 says. Each root event takes `version` and `production` from the unit's latest `deployed` event in the Env (the newest by file name at the canonical path, `deploys/<unit>/<env>/`, and for unit `default` also the pre-unit `deploys/<env>/`, since 2026-12-22), and `sha`, `ref` and the run facts from the checked-out commit and the run.
    - All root events of a run, with the clone's pending events, go out in one commit through `push_events`; pending is kept only for `source` `local`.
- Ticket 18 as built, where it departs from "Report" or is more specific:
    - The report reads only the events at their canonical path and warns about every other file under `deploys/`, which `--prune` deletes once older than `deploy_events_keep_days` (decision 3). As built, events of the old `deploys/<env>/` layout stopped counting and `--prune` deleted them; since 2026-12-22 (decision 3 amended) they count as unit `default` and go only by age. It lists `deploys/` with object ids and reads each file by its object id, so a name that is not UTF-8 or a gitlink is a stray, not an abort; `--prune` deletes an entry only while it holds the object the report read. Lead time's range start reads `deploys/<unit>/<env>/`, and for unit `default` also `deploys/<env>/` since 2026-12-22. A local `deployed` event, named by its UUID run id, now starts the range too (the old file-name check took digits only).
    - Pairing reads `checks` and `failed_checks` (ticket 17) when an event has them. An event with none, or empty lists, ran every check: a failing run that names no checks is covered only by a passing run that names none either. A passing run covers the checks failed since the deploy's last recovery, so a failure after a recovery starts a new count. A release failed only by a `Regressed-in` fix recovers at its latest fix, without waiting for a passing check. Runs of the same second read a failure before a pass, whatever order they were stored in.
    - An event with no `source`, stored before the field, counts as `github-actions` in "Deploys by source", the only place events were recorded then.
    - A file whose JSON has a `schema` this bake cannot read, an integer above the known one or any non-integer value, is skipped before the 64 KiB cap and the model check, with a leading BOM, an integer of any length, or JSON that does not parse but holds a `"schema":` key with any value but an integer up to the known one. The prune list, with a reason per path, follows the report in stdout or the step summary; under `bake -n` it lists what it would delete and pushes nothing. The commit message is `chore(deploy-events): prune N files from deploys/`.
    - The warning for a deploy with no `run_id` now covers `deployed` events only.
