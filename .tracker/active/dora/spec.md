# Deploy events for DORA metrics in the zerv flow

Status: needs-triage

Written on 2026-12-19 from the deploy-event design (agent-home wiki, `dora-zerv-flow.md`, "Deploy-event design") and its grilling the same day, with the maintainer's answers to the grilling's four escalations. Amended the same day with the maintainer's decisions on the two-part deploy; every name is accepted. Q21 was decided the same day. The maintainer confirmed the lead-time rule (decision 10) the same day. Tickets are in `issues/`; they build on the `integration/dora` branch, which lands on `main` as one squash merge only on the maintainer's word, since every merge to `main` releases to PyPI.

## Problem Statement

A maintainer of a zerv-flow repo cannot measure three of the five DORA metrics. Deployment frequency and lead time can be rebuilt from tags, releases and job times, but nothing records which release failed or when it was fixed, so change fail rate, failed deployment recovery time and rework rate are unknown in every repo that uses the flow. Rebuilding even the first two from GitHub data each month is slow, and it loses what only the deploy job knows: which Env it deployed to, whether that was production, and whether the change went live and stayed healthy.

A deploy also has two parts that today's `deploy` command does not tell apart: sending the change out, and waiting until it is live. A Helm deploy, for example, runs `helm upgrade`, then waits for the rollout and runs post-deploy steps, while its smoke tests stay in `check-deploy`. The moment the change goes out is when lead time ends; a failure while waiting is a change failure, not a failed deployment.

## Solution

A repo opts in by adding one Space, `DeployEventsSpace`, to its Root bakebook. From then on:

- `bake deploy` runs in two phases: the `deploy` phase sends the change out (an upload, a `helm upgrade`), then the `settle` phase waits until it is live (a rollout, propagation, the new version served). A repo adds its wait steps to `settle`; `check-deploy` checks health only and does not wait.
- In CI, `bake deploy` writes a `deployed` event between the `deploy` phase and `settle`. A failed `settle` step writes `check-failed`. `bake check-deploy` writes `check-passed` or `check-failed`. Each event is a small JSON file.
- When a ci or cd run completes, the `record-deploy-events` workflow commits that run's event files to a data-only branch, `bake-data` by default, in one commit.
- A fix PR names the release it fixes with a `Regressed-in: vX.Y.Z` line as the last paragraph of its body. A PR check validates the line, and the squash commit carries it to `main` as a git trailer. The trailer means users saw degraded service from vX.Y.Z and it needed an unplanned fix (a hotfix, rollback, fix forward or patch), which is DORA's change failure. A fix for a defect no user saw, or routine planned work, does not carry the trailer (Q32, maintainer, 2026-12-20). This bullet owns the meaning in the spec; for users, "Deploy events" in `docs/site/bakelib/spaces.mdx` states it, and `bake check-regressed-in --help` and `regressed-in.yml` point there.
- A monthly workflow runs `bake deploy-report`, which writes the five DORA metrics (deployment frequency, lead time, change fail rate, failed deployment recovery time, rework rate) for production deploys, and a table of every Env's deploys, to the run summary, then deletes events older than the retention.

Nothing changes for a repo that does not add the Space, apart from the squash commit message (see Decisions, 3).

## User Stories

1. As a maintainer, I want to opt in by adding one Space to my bakebook, so that I do not wire workflows by hand.
2. As a maintainer, I want the opt-in to work wherever the Space sits among my bakebook's bases, so that I do not learn an MRO rule.
3. As a maintainer, I want each successful deploy in CI recorded with its Env, version, commit and time, so that deployment frequency comes from data rather than guesses.
4. As a maintainer, I want a deploy whose `deploy` phase failed to record nothing, so that a failed upload never counts as a deployment.
5. As a maintainer, I want a failed `check-deploy` after a passing deploy to mark that release a change failure, so that failures my checks catch need no manual step.
6. As a maintainer, I want `check-deploy` to keep exiting non-zero when a check fails, so that recording never hides a red check.
7. As a developer running `bake deploy` or `bake check-deploy` on my machine, I want nothing recorded, so that local trials never pollute the data.
8. As a developer, I want `bake -n` and a Registry `--dry-run` to record nothing, so that rehearsals are not deployments.
9. As a maintainer, I want a deploy with no checks to still record `deployed` but no check result, so that it counts as a deployment and "no checks" never reads as "checks passed".
10. As a maintainer, I want pre-releases (betas and release candidates published from PRs) excluded from production, so that DORA counts only what users get by default.
11. As a maintainer, I want my stack's production Registry counted as production by default (PyPI, npm, crates.io), so that I configure nothing in the common case.
12. As a maintainer with an unusual setup, I want to override which Envs are production in my bakebook, so that my repo carries its own rule.
13. As a maintainer, I want a fix PR to name the release it fixes in its body, so that recording a failure is one line where I already write.
14. As a maintainer, I want a PR check to fail when a `Regressed-in` line is malformed, misplaced or names a tag that does not exist, so that a typo never silently drops a failure.
15. As a maintainer, I want the squash commit to carry the PR body, so that the trailer reaches `main`.
16. As a maintainer, I want only fixes deployed within a window (14 days by default) after the broken release to count as its failure, so that a late, unrelated fix does not inflate the change fail rate.
17. As a maintainer, I want a release with several fixes, or with both a failed check and a fix, to count as one failure, so that the rate counts releases, not fixes.
18. As a maintainer, I want lead time measured from the first commit of each PR to the `deployed` event of its production deploy, including each sub-PR of an integration branch, so that lead time reflects real work.
19. As a maintainer, I want the event storage to live in my repo with no external service, so that the data stays with the code and costs nothing.
20. As a maintainer, I want the storage branch to hold only data, with no history from `main`, so that it never mixes with code.
21. As a maintainer in an org whose rulesets enforce branch names, I want to set the storage branch's whole name, so that I can pick a name the ruleset allows.
22. As a maintainer, I want a clear error naming the setting and the branch when a ruleset blocks the write, so that I know what to change.
23. As a maintainer, I want only one job per workflow to hold push rights, never the deploy jobs that hold publish tokens, so that a compromised publish step cannot push.
24. As a maintainer, I want concurrent workflows writing events to never lose one, so that the data is complete.
25. As a maintainer, I want a re-run of a workflow to add no duplicate deployment, so that re-runs do not inflate deployment frequency.
26. As a maintainer, I want the report in the Actions run summary, so that I read it where I already look.
27. As a maintainer, I want the report on stdout when I run it locally, so that I can check it without CI.
28. As a maintainer, I want a table of successful deploys per Env, split into from `main` and from PRs, so that I see non-production activity without it skewing DORA.
29. As a maintainer, I want events older than a retention (183 days by default) deleted by the report job, so that the branch stays small.
30. As a maintainer, I want the retention and the fix window as settings in my bakebook, so that I tune them without editing workflows.
31. As a maintainer whose deploy jobs are hand-written, I want to add the upload step myself, so that I can still opt in.
32. As a maintainer of a repo that does not opt in, I want no new job, workflow or step, so that the feature costs me nothing.
33. As a maintainer, I want to add the steps that wait for my change to go live to a `settle` phase of `deploy`, so that waiting is part of deploying and `check-deploy` stays a health check.
34. As a maintainer, I want a failed `settle` step to record a change failure, so that a change that went out but never came up counts against the release.
35. As a maintainer, I want `deploy` to keep exiting non-zero when a `settle` step fails, so that recording never hides a red deploy.
36. As a maintainer, I want the report to show rework rate, the share of production deploys that are unplanned fixes, so that I see how much of my deploying is spent repairing production, with no new event field to record.

## Decisions (maintainer, 2026-12-19)

1. **The opt-in is a child class of the deployable Space.** `DeployEventsSpace` subclasses the private base that declares `deploy` and `check-deploy`, and the recording is part of those two commands, not a separate emit command. A repo opts in by listing the class.
2. **Pre-releases are not production deploys.** The decision lives in the Python class the repo uses, a seam with a stack default, never in workflow YAML.
3. **Squash commits take the PR title and body.** `SquashMergeGitHubSettingsSpace` declares `squash_merge_commit_title: PR_TITLE` and `squash_merge_commit_message: PR_BODY`, for every repo listing it. bakefile's own bakebook drops its override, which becomes redundant.
4. **The storage branch is an orphan branch holding only data.** It shares no history or file with `main`, and the first write creates it empty. `security.yml` keeps no exclusion for it: pushes made with `GITHUB_TOKEN` start no workflow run.
5. **`deploy` has two phases.** The `deploy` phase sends the change out; then `DeployEventsSpace` records `deployed`; then a named phase, `settle`, waits until the change is live. `check-deploy` checks health only, with no waiting. A repo adds wait steps to `settle`. Lead time ends at the `deployed` event.
6. **A failed `settle` step records `check-failed`.** It is a change failure; recovery ends at the next production deploy whose check passes.
7. **`deployed` is always recorded** once the `deploy` phase passes, checks or no checks; only the check events are absent when a deploy has no checks.
8. **Every name in "Accepted names" is accepted**, `settle` included.

9. **Registry waits move into `settle` (Q21).** A Library's wait for the Registry to show its upload moves from `check-deploy` into `settle`, leaving `check-deploy` one check with no retry: npm's wait for its last Publish phase (the maintainer), and PyPI's and crates.io's by the same rule (the COO). npm's waits between Publish phases stay in the `deploy` phase. Ticket 07.
10. **Lead time runs from a PR's first commit to its production `deployed` event.** A pre-release deploy from a PR never restarts the clock, and `range_start` only picks which changes are new to a deploy (see "Fixes and lead time").
11. **The report includes rework rate (Q25, maintainer, 2026-12-19).** DORA's 2024 report (dora.dev) defines it as the share of deployments that are unplanned and made to fix a user-facing problem in production. A rework deploy is a production deploy whose `fixes` is non-empty (it carries a `Regressed-in` trailer), or the first production deploy after a release that had a production `check-failed`, even without a trailer. Rework rate is rework deploys over production deploys in the report month, each deploy counted once, as deployment frequency counts. It adds no event field: it reads what tickets 02 and 04 already record. Amended on 2026-12-20 (Q31): a rollback to an older version also counts as rework; the "Report" section owns the rule.

Carried from the design (2026-12-19): DORA counts production only; no revert detection (a revert carries `Regressed-in` like any fix); no GitHub Deployments; a failed `check-deploy` after a passing `deploy` is a change failure (Q18); a deploy counts once per workflow run, so a re-run attempt adds nothing and a rollback redeploy of an earlier version counts again (Q29); storage in plain git, not issue comments.

## Implementation Decisions

### Opt-in

- `DeployEventsSpace` overrides a private hook that the private deployable base defines as a no-op, `_with_deploy_event(steps, kind, env, version)`. The three builders of `deploy` and `check-deploy` (the plain, the versioned and the Library deployable Spaces) pass their steps through it. No builder overrides the hook, so `DeployEventsSpace`'s override wins in any base order.
- A second private hook with a `False` default on `BaseSpace`, beside `_get_deploy_jobs()`, returns `True` in `DeployEventsSpace`. The zerv flow Space reads it to render every workflow part below. One opt-in drives everything; stack Spaces stay neutral of GitHub (ADR 0011).
- The Space's settings are prefixed ClassVars, the pattern of `dvc_keep_days`: `bake_data_branch`, `deploy_events_keep_days`, `deploy_events_fix_window_days`.

### Event capture

- `deploy` gains a last phase, `settle`, in every deployable Space whether or not a repo opts in; it is empty by default. The `deploy` phase comes before it.
- `deployed` is a step that runs after every step of the `deploy` phase and before `settle`. `deploy` is `fail_fast`, so the step runs only when the `deploy` phase passed, and the event is written whether or not `settle` has steps.
- Accepted gap, not covered (Q28, maintainer, 2026-12-20): deploy steps belong in `_get_deploy_steps()`. A step a subclass adds to the result of `super().deploy()` in a hand-written `deploy` override is placed after the `record-event` step, so it may run after `deployed` is recorded. The user docs say so.
- A failed `settle` step writes `check-failed`. `deploy` is `fail_fast` and the grilling found that a step after a failed one is skipped, so a record step after `settle` would never run: each `settle` step is wrapped to write the `check-failed` event itself, once, before it re-raises. `deploy` still exits non-zero.
- `check-passed` and `check-failed` come from a last step of `check-deploy`. `check-deploy` is not `fail_fast`, so the runner reaches the step after a failed check; each check step is wrapped to note its own failure, and the record step reads the notes. The command still exits non-zero. Verified in the grilling's experiment with a failing parallel step, and by `test_a_failing_serial_check_still_runs_the_record_step` in `tests/unit/bakelib/spaces/deploy_events/test_capture.py`.
- The `check-deploy` record step is added after the `no-checks` stand-in is decided; a `check-deploy` with no checks gets no record step and writes no check event. `deployed` is unaffected.
- The record step returns Skip off GitHub Actions, under `bake -n`, and under a Registry `--dry-run`.
- Each event is one JSON file under `deploy-events/` in the workspace, as `dist/` is for builds. Fields: `schema` (1), `repo`, `env`, `version`, `sha`, `ref`, `event_name` (the GitHub event, so the report splits PR deploys from `main` deploys), `kind`, `time` (UTC), `run_id`, `run_attempt`, `run_url`, `production`, `range_start`, `fixes`, `changes` (one entry per change with its PR number, first-commit time and source), `lead_time_source`.
- Env: the Registry for a Library, `str(self.env)` for an Env Bakebook, else `default`.
- Production: the event's Env is in `_get_production_envs()` and its version is not a pre-release in the version format the Space already uses (PEP 440 for Python, semver for npm and crates.io). Stack defaults: Python `pypi`, Node `npm`, Rust `crates`; the base default is `prod` and `default`. A repo overrides the seam in its bakebook.
- A record step that cannot compute `fixes` or lead time still writes the event, with `lead_time_source: none`, and returns Warn: a deploy never turns red over bookkeeping, and the warning shows in the run summary.

### Fixes and lead time (production events only)

- Range start: fetch the storage branch read-only and take the newest `deployed` production event of the same Env whose sha is an ancestor of HEAD; else the previous `v*` tag before HEAD; else HEAD alone. The start sha is stored as `range_start`.
- `fixes`: the `Regressed-in` trailers of the first-parent commits in the range, read with git's own parser on each message (`git log --format=%B`) with GitHub's appended co-author block removed: cut the message at the last line that is exactly `---------` when only blank lines and `Co-authored-by:` lines follow it, then run `git interpret-trailers --parse --no-divider`, the same parse as the PR check, so the two agree. GitHub adds that block after the PR body, so the body's last paragraph is no longer the message's last, and `git log --format=%(trailers)` alone would miss the fix.
- First commit of each change, in order: a merge commit's second parent; else the squash title's `(#N)` and `git fetch origin refs/pull/N/head`, one level deeper for a sub-PR of an integration branch; else the oldest commit's author date. Each change records which source gave its time.
- A shallow clone gives `lead_time_source: none`, never a wrong time.
- Lead time runs from each change's first commit (the first after the PR branched from its base) to the production `deployed` event that ships it. A pre-release deploy from a PR never restarts a change's clock.
- `range_start` only picks which changes are new to this deploy, so no change counts twice; it is never the start of lead time. Example: v1.4.0 deploys to prod on Dec 10; PR A has its first commit on Dec 1 and merges on Dec 12; PR B has its first commit on Dec 14 and merges on Dec 15; v1.5.0 deploys to prod on Dec 16. The range v1.4.0..v1.5.0 picks A and B. A's lead time runs from Dec 1 to Dec 16, B's from Dec 14 to Dec 16.
- Opted-in deploy jobs check out with `fetch-depth: 0` and `filter: blob:none`, the checkout action's own options.

### The `Regressed-in` PR check

- What the trailer means, and when a PR carries it: the `Regressed-in` bullet of "Solution".
- `bake check-regressed-in` reads the PR body, parses it with `git interpret-trailers --parse --no-divider`, and fails when a `Regressed-in` value is not `vX.Y.Z`, when the tag does not exist on the remote, or when the body mentions `Regressed-in:` outside the trailer block (git reads a trailer only in the last paragraph, on its own; verified in the grilling). A body with no trailer passes.
- `regressed-in.yml` runs it on `pull_request` `opened, edited, synchronize, reopened`, as `semantic-pull-request.yml` does, since `ci.yml` does not run on `edited`. The body reaches the command through an `env:` entry, never inlined into `run:`.

### Storage branch

- One bakelib helper writes to the branch with git plumbing and a temporary index, never touching the checkout: fetch the branch tip (absent: start from an empty tree, no parent), read the tip into the temporary index, add blobs and remove paths, write the tree, commit, push `<commit>:refs/heads/<branch>` without force. A push rejected as not a fast-forward rebuilds from the new tip and retries, up to 10 attempts with 0 to 0.5 s jitter. Deletes are recomputed from each fresh tip, so a racing writer's new file is never lost.
- A commit whose tree equals its parent's is skipped, so a re-run that writes the same paths commits nothing.
- Layout: `deploys/<env>/<UTC time>-<version>-<kind>-<run id>.json`. The path is rebuilt from the event's validated fields, never taken from the file name in the artifact.
- Any other rejection (a ruleset, a protected branch, missing rights) stops with an error that names the branch, the `bake_data_branch` setting and git's own message.

### Workflow wiring

- Each opted-in deploy job, inline or in a reusable deploy workflow, ends with an `upload-artifact` step: name `deploy-event-<registry>-<run attempt>`, path `deploy-events/`, `if-no-files-found: ignore`, `retention-days: 7`, `if: ${{ !cancelled() }}`.
- `record-deploy-events.yml` runs on `workflow_run` of the workflows with a `DeployJob` (ci and cd when there is none), `types: [completed]`, so on every conclusion. Its one job skips a run whose `head_repository` is not this repo, and a `pull_request` run whose `actor` or `triggering_actor` is a bot; it holds `actions: read` and `contents: write`, and runs: checkout of the default branch, setup, `download-artifact` with `pattern: deploy-event-*`, `merge-multiple: true` and `run-id: ${{ github.event.workflow_run.id }}`, then `bake record-deploy-events --run-id` with that id, passed through `env:`. That command exists only because the deploy jobs hold publish tokens and no push rights: it validates each event file, refuses every file when one names another run, and hands them to the storage helper in one commit, and does nothing else. With no file it exits 0 without fetching or pushing.
- GitHub starts a `workflow_run` workflow only once its file is on the default branch, so in a repo that opts in, or in this repo before the release that ships the workflow, a pull request's deploys record nothing until then.
- A repo whose deploy jobs are hand-written adds the upload step itself; the record workflow follows ci and cd.
- `deploy-report.yml` runs `bake deploy-report` monthly and on `workflow_dispatch` from the release branch only (its job skips a manual run from any other branch, since it runs the checked-out code with a write token), with `contents: write` for the prune.

### Report

- `bake deploy-report` reads every event from the fetched branch tip without a checkout, reports the previous calendar month (UTC) by default, writes Markdown to the CI context's summary file (`$GITHUB_STEP_SUMMARY` on GitHub Actions) when there is one and to stdout otherwise, then deletes events older than `deploy_events_keep_days` through the storage helper.
- DORA, production events only (five metrics): deployment frequency counts the first `deployed` event per deploy, identified by its Env, version and workflow run (Q29); lead time is the median of the `deployed` event's time minus first-commit time over the changes of those deploys; a release is failed when a production `check-failed` (from `settle` or `check-deploy`) follows its `deployed` event, or when a production deploy within `deploy_events_fix_window_days` of it carries a fix naming its tag; such a delayed fix marks only the first deploy of that version per Env, never a later redeploy of it, while a `check-failed` marks the deploy of its own workflow run; recovery runs from the failed release's production deploy to the later of its last fix's production deploy and the next production deploy whose `check-deploy` passed. Rework rate is rework deploys over production deploys in the month, where a rework deploy carries a fix that is not late (below; a fix naming a release with no production deploy in the Env counts), or is the first production deploy after a release with a production `check-failed` (decision 11), or is a rollback: a production deploy whose version is older than the version of the previous production deploy in the same Env (Q31, maintainer, 2026-12-20). A rollback after a failure found later by a `Regressed-in` fix carries no fix, so only this rule counts it. Versions compare by SemVer 2.0.0 precedence (Q37, maintainer, 2026-12-20): `zerv render <version> --output-format semver` normalizes each distinct version once per report (`v1.2.3` is `1.2.3`, `1.2` is `1.2.0`, `1.0.0a1` is `1.0.0-alpha.1`), and the report's own comparator orders the result by SemVer section 11, with no added dependency: the numeric core first, a pre-release below its release, pre-release identifiers dot by dot (numeric ones numerically, a numeric one below an alphanumeric one, the longer list higher when one is a prefix of the other), and build metadata ignored, so `1.0.0+build.6` then `1.0.0+build.5` is no rollback. An unversioned deploy, or a version zerv cannot render as SemVer (zerv missing or failing included), is never a rollback, and the report lists each such version it compared in a "Left out of the rollback rule" note. A known gap: zerv renders a PEP 440 post-release such as `1.0.0.post1` as `1.0.0-post.1`, a SemVer pre-release, so it ranks below `1.0.0` and a rollback across it is read the wrong way round. A future `zerv compare` command may replace the comparator. A deploy that matches several rules counts once. No production deploys in the month means no rate.
- The fix window (Q33, maintainer, 2026-12-20): `deploy_events_fix_window_days`, 14 by default, is this project's convention for when a month's figures become final, not DORA's: no industry source sets a fixed window, and Google's Four Keys has none. A fix is on time when its production deploy is at most the window after the first production deploy of the version it names in the same Env, 14 days included. A late fix is listed on a "Late regressions" line of the report, naming the Env, the version, the fix's PRs (else its commit) and the days between the two deploys, and counts in neither change fail rate nor rework.
- Non-DORA table: successful deploys per Env, split by `event_name` into from PRs and from `main`.

## Threat model

The code pushes, so this section bounds what it defends.

**The asset.** The `record-deploy-events` job and the report job hold a `GITHUB_TOKEN` with `contents: write` on the whole repo. The design keeps that token out of every job that holds a publish token and away from a pull request's code, since both jobs run the default branch's code, and keeps it from writing anywhere but the storage branch.

**The environment, and what is trusted or defended in each part:**

- Environment variables: the job's environment is trusted, since whoever can set it in `record-deploy-events` already controls the workflow. The helper still runs git with `GIT_DIR`, `GIT_WORK_TREE`, `GIT_INDEX_FILE`, `GIT_OBJECT_DIRECTORY`, `GIT_ALTERNATE_OBJECT_DIRECTORIES`, `GIT_NAMESPACE`, `GIT_CONFIG_PARAMETERS`, `GIT_CONFIG_COUNT`, every `GIT_CONFIG_KEY_*` and `GIT_CONFIG_VALUE_*`, `GIT_SSH_COMMAND`, `GIT_ASKPASS` and `GIT_EXEC_PATH` removed and its own `GIT_INDEX_FILE` set, and sets author and committer through its own variables, so a value an earlier step left behind does not redirect a write by accident. With the full-tree check under the target ref below, this scrub guards against accidents; it is not a security boundary.
- Git configuration: the checkout's own `.git/config` and the runner's global and system git config are trusted, since a pull request cannot change them in CI and whoever can change them already controls the workflow.
- Working-tree configuration: blobs are hashed with `--no-filters`, so a `.gitattributes` filter never runs; the push runs with an empty hooks path, so no installed hook runs with the token in reach.
- The `workflow_run` payload: the run id, head repository, event and actors are GitHub's, not the run's code; the run id reaches the shell through `env:`, never inlined.
- Event content: an artifact file is untrusted input, downloaded after setup so it cannot change what runs. The record command parses it as JSON against the schema, checks that `env`, `version`, `kind` and the run id match strict patterns, and caps its size. A path with `..`, a slash in a field, or a symlink is refused.
- The target ref: the helper pushes only a fully qualified `refs/heads/<bake_data_branch>`, takes the tip only from the `git ls-remote` line whose ref is exactly that name (so `refs/heads/a/refs/heads/<bake_data_branch>` is ignored), fails before the push when the written tree's paths differ from the tip's minus deletes plus adds (git drops `../x` or `.git/x`, or a file/folder clash drops a stored path), refuses a name `git check-ref-format --branch` rejects, refuses the branch the job checked out and the remote's default branch, and never force-pushes.
- A ruleset on the branch: the push fails; the helper stops with the named error above and does not retry a rejection when the branch tip has not moved since its fetch.
- Other writers racing (another run's `record-deploy-events`, the report's prune): the non-force push is a compare-and-swap; the retry rebuilds adds and deletes from the new tip.
- The token itself: the helper uses the credentials `actions/checkout` persisted, never puts the token in a URL or an argument, and never prints git's environment.

**Not covered:**

- Anyone with push rights writing forged events to the branch by hand. The data is advisory; a ruleset that limits who pushes is the repo's choice.
- A compromised dependency installed in `record-deploy-events` or the report job, which runs with the write token.
- A malicious maintainer, or a workflow edited to grant more.
- A hostile job environment or runner git config, such as a variable, `~/.gitconfig` or `/etc/gitconfig` set to redirect a write or run a program with the token: setting either already takes control of the workflow.
- Events from runs from forks, and from pull request runs started or re-run by a bot: the record job skips them, so they are lost.
- A cancelled run is recorded: a ci run cancelled by a newer push after its deploy job uploaded its event still completes, and `workflow_run` fires on every conclusion, so that event is committed. A deploy job cancelled before its upload step records nothing.
- A forged event from the same run: any job in the run, a same-repo pull request's own included, can upload a `deploy-event-*` artifact with that run's id, and the record job commits it when it passes the schema, with a forged `env` or `version`, confined to `deploys/` by the path checks. Accepted: such a pull request's author already has write access, and the forged event cannot run code with the write token.

**Not verified in the grilling.** A real `git push` rejection, the credentials from `actions/checkout`, and GitHub's ruleset error text (`GH013`) were not run: the grilling's guard blocked `git push`, so the publish step was modelled as a compare-and-swap `update-ref` on a bare repo. The storage helper's own tests must push to a local bare remote: a racing writer for the non-fast-forward rejection, and a `pre-receive` hook printing GitHub's ruleset message for the ruleset error.

## Accepted names (maintainer, 2026-12-19)

- Space: `DeployEventsSpace`.
- Phase of `deploy`: `settle`.
- Settings: `bake_data_branch = "bake-data"`, `deploy_events_keep_days = 183`, `deploy_events_fix_window_days = 14`.
- Commands: `bake deploy-report`, `bake check-regressed-in`, and `bake record-deploy-events` (the record workflow's commit command).
- Seam: `_get_production_envs()`.
- Private hooks: `_with_deploy_event()` and the flow's opt-in hook, `_records_deploy_events()`.
- Workflows and jobs: `.github/workflows/deploy-report.yml`, `.github/workflows/regressed-in.yml`, and `.github/workflows/record-deploy-events.yml` with its job `record-deploy-events` (proposed in the 2026-12-20 follow-up, in place of job `record-event`; awaiting the maintainer).
- Artifact `deploy-event-<registry>`, workspace folder `deploy-events/`, branch folder `deploys/`.
- Trailer `Regressed-in`.

## Testing Decisions

- Test external behaviour: the files a command writes, the commits that reach a remote, the workflow text the flow renders, the report a command prints. Not private call order.
- Unit tests cover every line (coverage runs on unit tests only). Real git runs in integration tests against temp repos and a local bare remote, each test in its own `tmp_path`, under 10 seconds.
- Prior art: `tests/unit/bakelib/spaces/base/test_deployable.py` and `test_steps.py` for stepped commands and step outcomes; `tests/unit/bakelib/spaces/github_actions/test_zerv_flow.py` with its `.expected` snapshots for rendered workflows; `tests/unit/bakelib/spaces/github_settings/test_github_settings.py` for declared repository settings; `tests/integration/fixtures/bakelib/test_clean.py` for real git in a temp repo; `tests/unit/bakelib/spaces/dvc/test_dvc_space.py` for a retention setting.
- The storage helper's integration tests push to a local bare remote, as "Not verified in the grilling" requires.

## Out of Scope

- GitHub Deployments, issue comments, or any external store.
- Automatic revert detection.
- A report across repos; each repo reports itself.
- A shipped CI context or workflow for a CI other than GitHub Actions; Further Notes says how a GitLab pipeline would call the commands.
- A Root bakebook that does not list `DeployEventsSpace` while a Non-root bakebook does: the flow sees only the Root bakebook's hook, so such a repo wires its jobs by hand.
- A migration: a repo opts in by editing its bakebook, and `bake mc sync` renders the rest.

## Further Notes

- The private hook on `BaseSpace` follows `_get_deploy_jobs()` and `_get_registry_jobs()`, which already sit there with empty defaults; it carries no GitHub text, so ADR 0011's neutral stack Spaces hold.
- A repo that re-decorates `check_deploy` with `fail_fast=True` loses `check-failed` events from `check-deploy`; a bake crash before any step (a bad version) records nothing. Both accepted in the grilling.
- Re-runs: a re-run's new attempt writes events with a new time, so a re-deploy of the same version (PyPI answers `ALREADY_EXISTS` and bake passes) adds a second `deployed` event; the report counts the first per deploy, since a re-run attempt keeps its workflow run (`run_id`).
- The storage branch is general: later bakelib features may store other data beside `deploys/`, which is why its setting has no `deploy_events_` prefix.
- Ticket 02 as built: the first phase of `deploy` is named `deploy` (`deploy:deploy` in `bd`; named `send` until the follow-up of 2026-12-20, renamed so the phases `deploy` and `settle` name steps the way `test` names `prepare` and `test`, while `deployed` names the event), and a step added with no `at=` lands there, so builders written before `settle` need no change. `_get_production_envs()` has its default on `_DeployableSpace`, not `DeployEventsSpace`, so the Library Spaces' overrides win whatever the base order. A missing or invalid `GITHUB_*` value, or a failed `git rev-parse HEAD`, writes the event with that field empty and `lead_time_source: none`, and warns; an invalid `env` or `version` (both in the file name) writes no event and warns.
- Ticket 04 as built: a production `deployed` event read from git has `lead_time_source: git`, and each change's `source` is `merge`, `pull-request` or `author-date`; a change whose pull request has no commit of its own has no time. A shallow clone, or any git failure, writes the event with `lead_time_source: none` and no `range_start`, `fixes` or `changes`, and warns. Range start reads the storage branch's `deployed` files newest first by name and stops at the first production event under HEAD, since a `blob:none` checkout fetches each file it reads; a file counts as `deployed` only when its name ends in `-deployed-<run id>.json`. `fixes` keeps every value in order, repeats included.
    - A failed fetch of a change's `refs/pull/N/head`, or of a sub-PR's, leaves that change's `first_commit_time` empty and warns; the other changes and `fixes` are kept.
    - A storage-branch event file that does not parse as a deploy event is skipped with a warning, and range start reads on.
    - A `Regressed-in` value that is not `vX.Y.Z` (a direct push to main skips the PR check) is dropped from `fixes` with a warning, and the event keeps its lead time.
- A `settle` step added in a hand-written `deploy()` override, outside the builder, records no `check-failed` (accepted by the COO, 2026-12-19); `--plan` hides an empty `settle` phase, as bake hides every empty phase.
- Concurrency at today's scale is low (one record job per run; `cd.yml` serialized by its concurrency group); the grilling's experiment ran 10 racing writers from two clones to one root commit and 10 files.
- Storage helper (ticket 01): a push the remote rejects (`[remote rejected]`) is retried like a non-fast-forward when the branch tip moved since the fetch, since a remote's own compare-and-swap failure has no fixed wording (git 2.54 says `incorrect old value provided` or `reference already exists`). The tip is read with `git ls-remote` and fetched by sha, not into `refs/remotes/`, so writers sharing a clone do not race on a tracking ref.
- `check-regressed-in` (ticket 03) reads the body from `--body`, else the `PR_BODY` variable, which `regressed-in.yml` sets in its `env:` entry. It parses with `--no-divider` as well as `--parse`: `git log` reads a commit's trailers past a `---` line, which `interpret-trailers` otherwise treats as the end of the message, and a Markdown rule in a PR body is one. Verified with git 2.54 on 2026-12-19.
- Ticket 05 as built: `record-event` in ci runs `if: ${{ !cancelled() && github.event_name != 'workflow_dispatch' && (contains(needs.*.result, 'success') || contains(needs.*.result, 'failure')) }}`, departing from the ticket's `!cancelled()`: no ci job writes on a manual run, and a pull request that skipped every deploy job gets no write token. Amended in the dogfood review (2026-12-20): ci's also skips a pull request from a fork or opened or pushed by a bot (`head.repo.full_name == github.repository`, `pull_request.user.type != 'Bot'`, no `[bot]` actor), since the job runs the checked-out code with the write token; a same-repo human pull request stays an accepted risk, as its author already has write access. cd's was `!cancelled()` alone; the same review added the some-deploy-ran guard and skips a manual run off the release branch (`github.event_name != 'workflow_dispatch' || github.ref == 'refs/heads/<release_branch>'`). The upload step's artifact is `deploy-event-${{ env.REGISTRY }}-${{ github.run_attempt }}`, so a re-run uploads beside the first attempt's artifact instead of failing on its name, and `record-event` commits both attempts' events; their storage paths differ by their UTC time, and two different events with one storage path are refused. The step comes after the job's catch-all steps block, so the inline deploy jobs still share one anchored step list. An opted-in deploy job that reads a version passes `--version` to `bake deploy` too (PyPI's included), so the `deployed` event names it; the `dist/` fallback stays. A missing version or run id is `none` in the storage path, and the branch holds each event as the validated event's JSON, not the artifact's bytes. `regressed-in.yml` installs the stack's dependencies but no `CiStep`.
- Ticket 06 as built: `bake deploy-report --month YYYY-MM` (default: the previous calendar month, UTC) reads every file under `deploys/` at the fetched tip with `git ls-tree -z` and one `git cat-file blob` per file, skipping a file that does not parse or that `git cat-file` fails to read with a warning; such a file is never pruned. A month with no following month (`9999-12`) is a usage error. A fix, a failed check and the rework rule match deploys of the same Env only. A fix naming a tag fails only the first deploy of that version in the Env, so a rollback redeploy of the version is not failed a second time. The first deploy is found in the retained history only, which leaves two accepted edges: once a version's first deploy is pruned after `deploy_events_keep_days`, a later rollback redeploy of it becomes its first deploy, which a fix within `deploy_events_fix_window_days` can fail; and a fault seen only in an old version's rollback redeploy never counts as a change failure. A deploy is identified by its Env, its version (none for an unversioned deploy) and its workflow run (`run_id`), so a re-run attempt of the same run counts once and a new run, even of the same `sha` or version, counts again: a rollback redeploy of an earlier version is a deploy, and its passing check ends a recovery (Q29, maintainer, 2026-12-20; versioned deploys were keyed on Env and version alone before). A deploy matches only checks from the same workflow run: the shipped templates run `check-deploy` in the deploy's job, so they always match, while a `check-deploy` in a separate run does not. A versioned deploy and an unversioned check, or the reverse, never match. An event with no `run_id` is counted on its own and matched to no check, and the report warns about each one. A deploy is rework after a failed release only when that release's `check-failed` came before it. A window edge counts: a fix deployed exactly `deploy_events_fix_window_days` after its release fails it. A release a check failed recovers only at a later production deploy whose check passed, and shows as "not recovered yet" until then; a release failed only by fixes, with no later passing deploy, recovers at its last fix's deploy. Change fail rate, recovery time and rework rate count the production deploys made in the month, so a fix in a later month can still mark an earlier month's release failed. The per-Env table counts the first `deployed` event per deploy, identified as above, from PRs when `event_name` starts with `pull_request`, else from `main`. `bake -n` prints the report to stdout even when `GITHUB_STEP_SUMMARY` is set. Prune deletes `deploys/` files whose event `time` is older than `deploy_events_keep_days`, in one commit, and only when there is one to delete. `deploy-report.yml` grants `contents: write` on its job, with `permissions: {}` at the workflow level, as arbitre's pedantic profile requires.
- Ticket 06 follow-up (2026-12-20): the rollback rework rule (Q31) and the late-fix rule (Q33) are in the "Report" section.
- Follow-up of 2026-12-20 (workflow_run and CI context), superseding ticket 05's `record-event`:
    - ci and cd hold no record job and no gate for one. `record-deploy-events.yml` records each completed run, as "Workflow wiring" says. Ci's manual-run and cd's release-branch gates are gone, since the record job runs the default branch's code; on a manual ci run only a `dry_run` deploy job runs, and it writes no event.
    - Re-runs: an event's `run_id` is its ci or cd run's id, which a re-run keeps, so `--run-id` takes each attempt's events and the report counts the deploy once. A `workflow_run` of a re-run downloads the artifacts of every attempt, and files the branch holds commit nothing.
    - The bot gate reads `actor.type` and `triggering_actor.type`; the payload has no pull request author, so a human's pull request a bot pushed to is skipped only when the bot started the run.
    - Portability: capture, `bake record-deploy-events` and `bake deploy-report` read every CI fact through `CiContext` (`bakelib.spaces.deploy_events.ci`), from `_get_ci_context()` on `DeployEventsSpace`; `GitHubActionsContext` is the only implementation. It holds the `GITHUB_*` reads, the run URL, `$GITHUB_STEP_SUMMARY`, the `github-actions[bot]` committer (`bake <bake@localhost>` with no context) and `refs/pull/{number}/head`; with no pull request ref, a squash `(#N)` commit's change takes its author date. The event validators accept a repo path of nested groups, any `refs/<kind>/` ref and any `https` run URL under the repo that ends in the run id, so the event schema is unchanged. `event_name` keeps GitHub's words: the report counts `pull_request*` as from PRs, so another CI's context maps its own name to `pull_request`.
    - A GitLab pipeline would: override `_get_ci_context()` in the bakebook with a `CiContext` reading `CI_PROJECT_PATH`, `CI_COMMIT_REF_NAME` as `refs/heads/` or `CI_MERGE_REQUEST_REF_PATH`, `CI_PIPELINE_ID` and `CI_PIPELINE_URL`, with an attempt of `1` since a retried job keeps its pipeline, map `merge_request_event` to `pull_request`, set `pull_request_ref = "refs/merge-requests/{number}/head"` and a summary file of its own; keep `deploy-events/` as a job artifact of each deploy job; add a last-stage job with `when: always` that needs them, holds a push token, and runs `bake record-deploy-events --run-id "$CI_PIPELINE_ID"`; and run `bake deploy-report` from a scheduled pipeline.
