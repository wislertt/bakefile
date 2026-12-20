# Deploy events on an orphan storage branch, written by one job

An opted-in repo keeps its deploy events in plain git, on a storage branch (`bake_data_branch`, `bake-data` by default) that is an orphan: it shares no history or file with `main` and holds only data, under `deploys/<env>/`. One helper writes it with git plumbing and a temporary index, never touching the checkout, and pushes without force. Only the `record-deploy-events` workflow holds `contents: write` for events: the deploy jobs, which hold publish tokens, upload their event as an artifact, and when their ci or cd run completes that workflow runs on `workflow_run`, with the default branch's code, and commits the run's events in one commit after validating each file. Amended on 2026-12-20: a `record-event` job at the end of ci and cd held the token before, and ran a pull request's code with it. Amended again on 2026-12-20 for Deploy units: events are stored under `deploys/<unit>/<env>/`, and events stored before the unit stay under `deploys/<env>/`, read as unit `default`.

## Consequences

- No job holds both a publish token and push rights, so a compromised deploy step cannot write to the repo, and `record-deploy-events` holds no publish token.
- No pull request's code runs with the write token, since `workflow_run` runs the default branch's code and reads the run's artifacts as data. GitHub starts it only once its file is on the default branch, so a repo's deploys before that record nothing.
- The record command takes only events that name the recorded run, this repo, the CI's server, the run's event and branch, and a time no later than now, and never rewrites an event the branch holds, so a same-repo pull request run cannot pass its events off as a push to `main`.
- A run cancelled after a deploy job uploaded its event is still recorded, since `workflow_run` fires on every conclusion.
- The branch never merges with `main`, so a pull request never shows it and `main`'s history stays code only. `security.yml` keeps no exclusion for it: a push made with `GITHUB_TOKEN` starts no workflow run.
- Every write is a non-force push, a compare-and-swap that retries from the new tip, so racing writers lose no file.
- A run from a fork, or a pull request run started or re-run by a bot, is not recorded, so its events are lost.
- An org ruleset that enforces branch names needs the branch renamed through `bake_data_branch`; the setting has no `deploy_events_` prefix because later features may store other data on the same branch.

## Considered Options

- **GitHub Deployments or issue comments.** Rejected: an external store bound to GitHub's API, and harder to read back in bulk than files in git.
- **Commit the events to `main`.** Rejected: it mixes data with code and every event would need a pull request or a bypass of `main`'s protection.
- **Push from each deploy job.** Rejected: it gives push rights to jobs that hold publish tokens.
- **A `record-event` job at the end of ci and cd.** Replaced on 2026-12-20: it ran the checked-out code, a pull request's included, with the write token, and a run cancelled by a newer push cancelled it too.
