# Managed workflow for a scheduled `bake dvc gc --cloud`

Status: needs-triage

Moved from agent-home's backlog on 2026-12-15. agent-home uses `DvcSpace` with an R2 remote and has no gc run, so its remote only grows.

## Problem

- `DvcSpace`'s docstring leaves a step to every consuming repo: "a scheduled `bake dvc gc --cloud` run in CI (checkout with full history; the `dvc_secret_keys` as repo secrets exposed as env)".
- Each repo writes the same workflow by hand, and a repo that forgets it keeps every unpinned object on its remote forever.
- bakelib already manages the rest of `.github/workflows/`, and `SecurityGitHubActionsSpace` already ships a scheduled workflow (`security.yml`, with a `cron`).

## Proposal

- An opt-in Space in the style of `SecurityGitHubActionsSpace`, for example `DvcGcGitHubActionsSpace`, that returns `.github/workflows/dvc-gc.yml` from `_get_managed_files()`. Keep `DvcSpace` itself free of GitHub Actions.
- The workflow:
    - runs on a weekly `schedule` plus `workflow_dispatch` (gc is idempotent, so any frequency is safe);
    - checks out with `fetch-depth: 0`, since gc derives its keep-set from origin's branches and `_fetch(cloud=True)` hard-fails on a partial view;
    - runs `bake dvc gc --cloud`.
- Credentials in an `{% editable %}` block, since repos differ:
    - repo secrets for each of `dvc_secret_keys` (`AWS_ACCESS_KEY_ID`, `AWS_SECRET_ACCESS_KEY`, `AWS_ENDPOINT_URL` for S3/R2), exposed as env;
    - or a `BWS_ACCESS_TOKEN` secret, with the step wrapped in `fnox exec --` (agent-home's setup).
- Once it ships, drop the "consuming repo still provides" paragraph from `DvcSpace`'s docstring and point at the new Space.

## Open questions

- `gc --cloud` takes its creds from `_dvc_env()`, which reads each key through `get_secret()`. Does `get_secret()` see env vars that the workflow sets when a repo chains fnox fetches (as agent-home's `bakefile.py` does), or does the fnox route have to be used in that case?
- Should the template derive the env names from `dvc_secret_keys` (a managed value), or leave the whole env block editable?

## Comments
