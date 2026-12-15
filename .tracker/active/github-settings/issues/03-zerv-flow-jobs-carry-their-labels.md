# 03: Zerv flow jobs carry the labels they read

Status: ready-for-agent

**Blocked by:** 01

**What to build:** A repo on the zerv flow that lists `GitHubSettingsSpace` gets `pre-release` from `ZERV_CI_VERSIONING` and `deploy` from `ZERV_CHECK_DEPLOY_LABEL` in `.github/settings.yml`, and a company Space's ci deploy job declares its own `deploy-<env>` label with `labels=`. A label leaves the file when the job that reads it leaves the flow. Two flow jobs declaring one label differently fail sync naming the workflow and both jobs. See the spec's "Labels existing code requires" and "Zerv flow jobs".

- [ ] `ZervFlowJob` gains `labels: tuple[GitHubLabel, ...]`, empty by default; every existing `ZervFlowJob(name, text)` keeps working.
- [ ] `PRE_RELEASE_LABEL` (`pre-release`, `fbca04`, "Version this pull request as a pre-release and run its pre-release deploy jobs") and `DEPLOY_LABEL` (`deploy`, `0e8a16`, "Run the deploy jobs gated on this label") are exported from `bakelib.spaces.github_actions`.
- [ ] The `check-pre-release` job and the `check-deploy-label` gate are built from their YAML files and given their labels in Python; the YAML job files stay job text only. `ZERV_CHECK_DEPLOY_ENV_LABELS` declares no label.
- [ ] `_caller_job` keeps the original job's labels; generated deploy jobs carry none.
- [ ] `ZervFlowGitHubActionsSpace._get_github_labels()` adds the labels of every ci and cd job of `_get_zerv_flow_jobs()` plus the `super()` list, and does not override `_get_github_repository_settings()`.
- [ ] Two jobs in one kind declaring one label differently fail sync naming the workflow and both job names, as `_declared_jobs` does.
- [ ] Replacing a gate at its `index()` replaces its labels; switching to `ZERV_CI_VERSIONING_MINIMAL` drops `pre-release` from the file.
- [ ] Seam 1 tests: `pre-release`, `deploy` and a `deploy-staging` job label written, no repository setting from the flow, the job-level clash error. Seam 2: an expected file for a test Space composing `GitHubSettingsSpace` with a flow kind, the gates and a declared setting.
- [ ] Docs: item 5 covers how a flow job carries labels; "The zerv flow" section gains the squash-merge paragraph linking to item 6, and the `deploy(target)` example gains `labels=(GitHubLabel(f"deploy-{target}", ...),)` (ci only).
