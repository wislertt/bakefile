# Deploy events on an orphan storage branch, written by one job

An opted-in repo keeps its deploy events in plain git, on a storage branch (`bake_data_branch`, `bake-data` by default) that is an orphan: it shares no history or file with `main` and holds only data, under `deploys/<env>/`. One helper writes it with git plumbing and a temporary index, never touching the checkout, and pushes without force. In each workflow that deploys, only the `record-event` job holds `contents: write`; the deploy jobs, which hold publish tokens, upload their event as an artifact and `record-event` commits them all in one commit after validating each file.

## Consequences

- No job holds both a publish token and push rights, so a compromised deploy step cannot write to the repo, and `record-event` holds no publish token.
- The branch never merges with `main`, so a pull request never shows it and `main`'s history stays code only. `security.yml` keeps no exclusion for it: a push made with `GITHUB_TOKEN` starts no workflow run.
- Every write is a non-force push, a compare-and-swap that retries from the new tip, so racing writers lose no file.
- A pull request from a fork, or one opened or pushed by a bot, skips `record-event`, since it would run that change's code with the write token, so its events are lost.
- An org ruleset that enforces branch names needs the branch renamed through `bake_data_branch`; the setting has no `deploy_events_` prefix because later features may store other data on the same branch.

## Considered Options

- **GitHub Deployments or issue comments.** Rejected: an external store bound to GitHub's API, and harder to read back in bulk than files in git.
- **Commit the events to `main`.** Rejected: it mixes data with code and every event would need a pull request or a bypass of `main`'s protection.
- **Push from each deploy job.** Rejected: it gives push rights to jobs that hold publish tokens.
