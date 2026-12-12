# Generated deploy jobs in the top-level workflow, for trusted publishing

A Library's deploy job uploads by trusted publishing (OIDC), so no Registry token is stored anywhere. PyPI does not accept trusted publishing from a reusable workflow ([pypi/warehouse#11096](https://github.com/pypi/warehouse/issues/11096), open for years), so the deploy jobs sit in full in `ci.yml` and `cd.yml` instead of calling a reusable workflow as every other zerv flow job does. bakelib renders them from one template, one job per Registry the project lists, so no repo writes them by hand.

## Consequences

- The same job text repeats per Registry in each workflow. The rendered jobs share one pin per action, so a pin bump is one edit.
- A trusted publisher names the exact workflow file, so each Registry needs one registration per workflow that deploys to it (PyPI and TestPyPI for both `ci.yml` and `cd.yml`). Moving the jobs back into a reusable workflow means re-registering on every Registry and storing tokens again, which this change revoked.
- `build` stays a reusable workflow: it needs no OIDC and no secret.
- crates.io reads only the top-level workflow from the OIDC token, so zerv's crates upload stays in its reusable workflow.

## Considered Options

- **A reusable deploy workflow with stored tokens** (today's `publish.yml`). Rejected: a token in every repo's secrets, and one on each developer's machine, to rotate and to leak.
- **Wait for PyPI to accept reusable workflows.** Rejected: no sign of it landing.
- **Hand-written deploy jobs per repo.** Rejected: the same 25 lines in every repo, drifting apart.
