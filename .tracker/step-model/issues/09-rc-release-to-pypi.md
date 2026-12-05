# 09: rc release to PyPI

Type: grilling

Status: resolved

## Question

How does bakefile publish a release candidate to PyPI from a `release/N` branch, so the step model's breaking changes can be tried in the work repos before they reach `main`, without any downstream repo getting an rc it did not ask for?

To settle: what triggers the PyPI publish (every push to a labelled `release/*` pull request, or a manual dispatch), the version shape and how many versions one release branch may publish (PyPI versions are permanent), how a downstream repo opts in (project dependency, the global `pipx:bakefile` in mise, a standalone `bakefile.py`), whether an rc gets a GitHub pre-release, and whether the step model ships as the first rc.

## Found before this ticket (2026-12-02, while grilling setup-dev and update as stepped commands)

- **Today's CI** (`.github/workflows/ci.yml`): a pull request from `release/*` or `develop` with the `pre-release` label gets a clean pre-release version (schema `standard-base-prerelease-post`) and a tag (`tag-pre-release`), and publishes to Test PyPI only. Test PyPI is a poor channel for downstream trials: dependencies do not resolve from it without extra index settings.
- **Version shape:** zerv gives `1.0.1-rc.1.post.3` on a release branch with a pre-release tag (zerv README), `1.0.1rc1.post3` in PEP 440.
- **Project dependencies are safe by default.** Most downstream repos pin `bakefile[lib]>=0.0.N` with a final version, and uv skips pre-releases for such a requirement.
- **Two repos would pick up an rc** on `uv lock --upgrade`, because their lower bound is itself a pre-release, which opts the package in under uv's default: zerv (`bakefile>=0.0.42a0`) and data-kit (`bakefile[lib]>=0.0.60a0`). Both bounds need a final version before the first rc.
- **The global `bake` from mise is safe.** `"pipx:bakefile" = { version = "latest" }` (dotfiles, agent-home, af-abc-dags) does not pick up an rc: mise's pipx backend resolves `latest` with `latest_stable`, which drops every version `is_python_prerelease` matches, and installs `latest` as a bare `bakefile[locked]` requirement, which uv resolves without pre-releases (`src/backend/pipx.rs` in `jdx/mise`, read at mise 2026.12.0).

## Answer

Resolved 2026-12-02 by grilling.

### Trigger

Every push to a pull request from a `release/*` branch with the `pre-release` label publishes to PyPI. No manual dispatch and no second label.

- The gate is the condition that tags today (`is_valid` from `check-pre-release`: the label and a `release/*` or `develop` branch), so a tag and a PyPI version always exist together. This repo has no `develop` branch.
- The job is a `publish-pypi` call to `publish.yml` with `registry: pypi` and `PYPI_API_TOKEN`, written in `ci.yml`'s editable block beside `publish-test-pypi`. It is this repo's own job, not a bakelib template change, so no downstream repo's workflow changes.
- The job does not wait for `test` or `pre-commit`. The practice: get CI green without the label, add the label, rerun. After that every push publishes.
- Removing the label pauses publishing. There is no cap and no other switch. With ticket branches merging back into the release branch, each merge is a push and so a publish. This is by design.
- The Test PyPI job stays as it is (any labelled pull request, allowed to fail).

### Version

zerv's version as it comes: `0.0.NrcR.postM` (next patch, `rc` plus the branch number, `post` plus the commit distance), for example `0.0.95rc1.post3`. Published versions have gaps. PEP 440 orders them before the final: `rc1.post3 < rc1.post5 < 0.0.95`.

If `main` cuts the same patch from another merge while the release branch is open, the branch keeps its base until it takes `main` in, then moves to the next patch. Exact pins downstream are unaffected.

### Opting in

- **Project dependency (the supported way):** an exact pin, `bakefile[lib]==0.0.95rc1.post3`. A stable global `bake` is enough, since it re-invokes under the `bakefile.py`'s Python (`docs/reference/architecture.md`, load flow) and so runs the rc's code.
- **Global (allowed, manual):** `mise use -g 'pipx:bakefile[extras=locked]@0.0.95rc1.post3'`, and back to `latest` to leave. It matters only for the Global `bakefile.py` and repos that rely on the pipx copy (dotfiles, agent-home, af-abc-dags). No bakelib default ever points at an rc.
- **Leaving the trial:** replace the exact pin with `>=` the final version.

### Before the first rc

- zerv (`bakefile>=0.0.42a0`) and data-kit (`bakefile[lib]>=0.0.60a0`) get final-version lower bounds, done by hand in those repos. They are the only two that would take an rc unasked on `uv lock --upgrade`.
- To confirm on the first rc: that mise installs an exact rc version for `pipx:bakefile`. Only `latest` was read in mise's source.

### GitHub release

None. An rc gets its git tag only (`tag-pre-release`, unchanged). semantic-release owns GitHub releases on `main`.

### The step model as the first rc

- The branch is `release/1`, giving `rc1` versions. Old `rc.1` tags exist only at `v0.0.2`, a different base version.
- `release/1` is the step model's integration branch, created from `main`. `feat/step-model` (the tracker and the glossary term) squash-merges into `feat/adopt-bakelib-next`, whose pull request changes its base from `main` to `release/1` and squash-merges there. Step model tickets branch from `release/1` and merge back.
- The `publish-pypi` job is the first step model change on `release/1` and reaches `main` with the step model. The `pre-release` label goes on only when the whole step model is complete on `release/1` (decided while slicing the spec into tickets, replacing "lint is published first"), so the first rc carries lint, setup-dev, update and foreach together. Every rc also carries adopt-bakelib-next's changes.
- It reaches `main` as a squash merge with no `[MAJOR]` or `[MINOR]` marker, so the breaking changes ship as the next patch (`.releaserc.mjs` makes every commit a patch otherwise), announced through the release notes.

### Words and records

- `GLOSSARY.md` has the term **Release candidate** (added with this ticket).
- No ADR: the channel is one workflow job, cheap to change or remove.
- The trial procedure (green CI, label, rerun; exact pin per repo; the global command; the two lower bounds) goes in `CONTRIBUTING.md` with the implementation.

## Comments

- 2026-12-04, amended: a beta comes before the release candidate. `develop` is created from `main` for this effort and is the integration branch: `feat/adopt-bakelib-next` and `feat/step-model` squash-merge into `develop`, not `release/1`. The pull request from `develop` into `release/1` with the `pre-release` label publishes betas (`0.0.95b1.postM`, zerv's flow label for `develop`). When the beta is stable, `develop` squash-merges into `release/1`, and the pull request from `release/1` into `main` with the label publishes release candidates as decided above. CI needed no change: the pre-release check already accepts `develop`. `GLOSSARY.md` gains **Beta**; `CONTRIBUTING.md` describes the branches.
- 2026-12-05, amended: no `release/1`. Betas publish from the pull request from `develop` into `main` with the `pre-release` label, and the trial passes when every downstream trial repo does (`.tracker/.scratch/beta-0.0.95/spec.md`, untracked). An rc is optional, decided at the end of the beta, and goes through a `release/N` branch only then. The release notes left the docs site: one untracked file beside that spec covers 0.0.94 to 0.0.95. leetcode-py (`bakefile[lib]>=0.0.57a0`) also has a pre-release lower bound; the lower bounds are fixed on each repo's trial branch, which merges only after the final release.
