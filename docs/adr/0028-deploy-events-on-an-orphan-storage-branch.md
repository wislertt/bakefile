# Deploy events on an orphan storage branch, written by the deploy itself

An opted-in repo keeps its deploy events in plain git, on a storage branch (`bake_data_branch`, `bake-data` by default) that is an orphan: it shares no history or file with `main` and holds only data, under `deploys/<unit>/<env>/`. `bake deploy` and `bake check-deploy` push their own event to it from wherever they run (GitHub Actions, any other CI or a laptop), with the git credentials at hand. The job that records therefore needs push rights, a risk the rulesets below bound. It is the only writer that also records deploys outside GitHub Actions.

## Consequences

- Each recording job holds `contents: write`. For a Registry split into three jobs that is `check-deploy-<registry>`, which holds no publish token (ADR 0026). A compromised step there, or a same-repo pull request's own code in a pre-release check job, can forge, rewrite or delete events, and can push any ref no ruleset protects. The data is advisory and the branch's history keeps every version. `GitHubSettingsSpace` declares rulesets that keep that token off the default branch and the final release tags (`bake-default-branch`, `bake-release-tags`), though not off pre-release tags, which a re-run pre-release job force-pushes; a repo without the Settings app, or without `GitHubSettingsSpace`, has no such guard.
- A local event is as trusted as the user's git credentials.
- A fork's pull request writes nothing: every deploying or writing job carries the trust gate, and a test enforces it.
- The branch never merges with `main`, so a pull request never shows it and `main`'s history stays code only. GitHub runs a push's workflows from the pushed commit, and the branch holds no workflow file, so no push to it starts a workflow and no trigger needs to ignore it.
- Every write is a non-force push, a compare-and-swap that retries from the new tip, so racing writers lose no file.
- An org ruleset that enforces branch names needs the branch renamed through `bake_data_branch`; the setting has no `deploy_events_` prefix because later features may store other data on the same branch.

## Considered Options

- **GitHub Deployments or issue comments.** Rejected: an external store bound to GitHub's API, and harder to read back in bulk than files in git.
- **Commit the events to `main`.** Rejected: it mixes data with code and every event would need a pull request or a bypass of `main`'s protection.
- **The `record-deploy-events` workflow on `workflow_run`.** Rejected: the deploy jobs upload events as artifacts and need no write token, but it records only GitHub Actions runs, runs only once its file is on the default branch, and `workflow_run` is a trigger every security scanner flags.
- **A `record-event` job at the end of ci and cd.** Rejected: it runs the checked-out code with the write token just as the check job does, and a run cancelled by a newer push cancels it too. ADR 0026 says when a separate record job becomes worth it.
