# Generated deploy jobs in the top-level workflow: the job with the publish token runs no project code

A Library's upload uses trusted publishing (OIDC), so no Registry token is stored anywhere. A Registry trusts any job with `id-token: write` in the workflow it knows, unless its trusted publisher names an environment. So a hijacked test or dev dependency could publish from any such job it runs in.

bakelib therefore renders three jobs per Registry into `ci.yml` and `cd.yml`, and no repo writes them by hand:

1. `build` runs the project's code with read access only. It makes and checks every file that ships.
2. `deploy-<registry>` holds the publish token. It downloads the files and runs the Registry tool's publish command, with no checkout, install, cache or bake.
3. `check-deploy-<registry>` runs the project's code again, without the token. It waits for the Registry, checks the release and records the deploy event.

The split is safe only while these rules hold:

- **`check-trust` gates every writing job.** One job with no permissions decides whether a run may write, so a fork's pull request never does, and the rule stands in one place.
- **`report` is apart from `test`.** Codecov and SonarQube need an OIDC token, and tests run the project's code. Each run of the test matrix has a `report` job of its own, on Linux, that starts right after it and reads its results as data. No result waits for another run's runner. The caller grants the token to the whole called workflow, so its `test` job names `contents: read` for itself.
- **Downloads go by artifact ID, and are counted.** A later job in the run can replace an artifact by name, but a replaced one gets a new ID.
- **`build` restores no cache**, so an earlier job cannot hand it files that ship.
- **`publish_command` is the one place to change an upload.** `bake deploy` and the upload job both run it, so a laptop and CI cannot drift apart.
- **The environment is named as the Registry**: `pypi`, `test-pypi`, `crates`, `npm`, with no option to rename it. A trusted publisher that names it refuses the token of every other job, such as `report`.

A deploy that is itself code, such as a GitHub release, Terraform or a service, stays one job.

## Consequences

- The jobs sit in full in the top-level workflow, since PyPI accepts no trusted publishing from a reusable one ([pypi/warehouse#11096](https://github.com/pypi/warehouse/issues/11096), open for years). Their text repeats per Registry and workflow. `build` stays reusable: it needs no OIDC and no secret.
- Each Registry needs one trusted publisher per workflow that deploys to it, and the split protects fully only once each of them names the environment.
- A project's own deploy step runs before the upload (in `build`) or after it (in the check job), never beside the token.
- A hijacked dependency in `build` can still change the files that ship. No split covers that.
- The check job holds `contents: write` when it records events, so a hijacked dependency there can forge events, push a ref no ruleset protects, and replace release files. Rulesets and GitHub's immutable releases bound this. A separate record job becomes worth it when release files cannot be made immutable, or when events start an automatic action.
- A published crate has no `.cargo_vcs_info.json`, and its `Cargo.toml.orig` is the manifest cargo normalized. The upload job packs the unpacked crate again, and cargo refuses a folder that holds either file.
- `deployed` is recorded some minutes after the upload, by the check job.
- Who can push a branch can write a job that names the environment. The environments have no branch rule or reviewer.

## Considered Options

- **A reusable deploy workflow with stored tokens.** Rejected: a token in every repo's secrets, and one on each developer's machine, to rotate and to leak.
- **A reusable deploy workflow for crates and npm, which accept one.** Rejected: a second shape for the same three jobs, and GitHub allows no `continue-on-error` on a job that calls a workflow.
- **Wait for PyPI to accept reusable workflows.** Rejected: no sign of it landing.
- **Hand-written deploy jobs per repo.** Rejected: the same lines in every repo, drifting apart.
- **Run a pinned bake in the upload job.** Rejected: it puts bakefile and its dependencies beside the token.
- **A prepare job per Registry between `build` and the upload.** Rejected: one more job each, for work `build` can do.
- **One check job for all Registries.** Rejected: an upload that waits for another Registry's check (`after`) would then wait for itself.
- **Select each job's steps with `--exclude` or `--phase`.** Rejected: the deploy tiers carry the jobs' names, and the command had tiers already.
- **Required reviewers on the environments.** Rejected: every release would wait for a person.
