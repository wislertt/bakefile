# Deploy events on an orphan storage branch, written by the deploy itself

An opted-in repo keeps its deploy events in plain git, on a storage branch (`bake_data_branch`, `bake-data` by default) that is an orphan: it shares no history or file with `main` and holds only data, under `deploys/<unit>/<env>/`. One helper writes it with git plumbing and a temporary index, never touching the checkout, and pushes without force. `bake deploy` and `bake check-deploy` push their own event through it, in GitHub Actions, in any other CI and locally, with the git credentials at hand. Amended on 2026-12-21 (the recording redesign): before, only the `record-deploy-events` workflow holds `contents: write` for events: the deploy jobs, which hold publish tokens, upload their event as an artifact, and when their ci or cd run completes that workflow runs on `workflow_run`, with the default branch's code, and commits the run's events in one commit after validating each file. Amended on 2026-12-20: a `record-event` job at the end of ci and cd held the token before, and ran a pull request's code with it. Amended on 2026-12-20 for Deploy units: events are stored under `deploys/<unit>/<env>/`, and events stored before the unit, under `deploys/<env>/`, are not read, and `bake deploy-report --prune` deletes them. The orphan branch and its helper stand; the 2026-12-21 amendment changes only who writes.

## Consequences

- Each recording deploy job holds `contents: write` beside its publish tokens, so a compromised deploy step, or a same-repo pull request's own code in a pre-release deploy job, can forge, rewrite or delete events, and can push any ref no ruleset protects. The data is advisory and the branch's history keeps every version. `GitHubSettingsSpace` declares rulesets that keep that token off the default branch and the final release tags (`bake-default-branch`, `bake-release-tags`), though not off pre-release tags, which a re-run pre-release job force-pushes; a repo without the Settings app, or without `GitHubSettingsSpace`, has no such guard.
- A deploy from a laptop or from another CI records too, marked by `source` (`github-actions`, `ci`, `local`), and a local event is as trusted as the user's git credentials.
- No workflow runs on `workflow_run` and no artifact carries events, so a deploy records as soon as the record step runs, before its file reaches the default branch.
- A push that fails locally leaves the event in `.git/bake/deploy-events/` under the clone's common git dir, and the next record step in that clone pushes it. In CI it warns and the event is lost.
- A fork's pull request writes nothing: every deploying or writing job carries the own-repo gate, and a test enforces it.
- The branch never merges with `main`, so a pull request never shows it and `main`'s history stays code only. GitHub runs a push's workflows from the pushed commit, and the branch holds no workflow file, so no push to it starts a workflow and no trigger needs to ignore it.
- Every write is a non-force push, a compare-and-swap that retries from the new tip, so racing writers lose no file.
- An org ruleset that enforces branch names needs the branch renamed through `bake_data_branch`; the setting has no `deploy_events_` prefix because later features may store other data on the same branch.

## Considered Options

- **GitHub Deployments or issue comments.** Rejected: an external store bound to GitHub's API, and harder to read back in bulk than files in git.
- **Commit the events to `main`.** Rejected: it mixes data with code and every event would need a pull request or a bypass of `main`'s protection.
- **Push from each deploy job.** Rejected on 2026-12-20, chosen on 2026-12-21: it gives push rights to jobs that hold publish tokens, which the rulesets bound, and it is the only writer that also records deploys outside GitHub Actions.
- **The `record-deploy-events` workflow on `workflow_run`.** Replaced on 2026-12-21: it recorded only GitHub Actions runs, ran only once its file was on the default branch, and `workflow_run` is a trigger every security scanner flags.
- **A `record-event` job at the end of ci and cd.** Replaced on 2026-12-20: it ran the checked-out code, a pull request's included, with the write token, and a run cancelled by a newer push cancelled it too.
