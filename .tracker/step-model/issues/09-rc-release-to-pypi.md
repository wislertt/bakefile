# 09: rc release to PyPI

Type: grilling

Status: open

## Question

How does bakefile publish a release candidate to PyPI from a `release/N` branch, so the step model's breaking changes can be tried in the work repos before they reach `main`, without any downstream repo getting an rc it did not ask for?

To settle: what triggers the PyPI publish (every push to a labelled `release/*` pull request, or a manual dispatch), the version shape and how many versions one release branch may publish (PyPI versions are permanent), how a downstream repo opts in (project dependency, the global `pipx:bakefile` in mise, a standalone `bakefile.py`), whether an rc gets a GitHub pre-release, and whether the step model ships as the first rc.

## Found before this ticket (2026-12-02, while grilling setup-dev and update as stepped commands)

- **Today's CI** (`.github/workflows/ci.yml`): a pull request from `release/*` or `develop` with the `pre-release` label gets a clean pre-release version (schema `standard-base-prerelease-post`) and a tag (`tag-pre-release`), and publishes to Test PyPI only. Test PyPI is a poor channel for downstream trials: dependencies do not resolve from it without extra index settings.
- **Version shape:** zerv gives `1.0.1-rc.1.post.3` on a release branch with a pre-release tag (zerv README), `1.0.1rc1.post3` in PEP 440.
- **Project dependencies are safe by default.** Most downstream repos pin `bakefile[lib]>=0.0.N` with a final version, and uv skips pre-releases for such a requirement.
- **Two repos would pick up an rc** on `uv lock --upgrade`, because their lower bound is itself a pre-release, which opts the package in under uv's default: zerv (`bakefile>=0.0.42a0`) and data-kit (`bakefile[lib]>=0.0.60a0`). Both bounds need a final version before the first rc.
- **The global `bake` from mise is safe.** `"pipx:bakefile" = { version = "latest" }` (dotfiles, agent-home, af-abc-dags) does not pick up an rc: mise's pipx backend resolves `latest` with `latest_stable`, which drops every version `is_python_prerelease` matches, and installs `latest` as a bare `bakefile[locked]` requirement, which uv resolves without pre-releases (`src/backend/pipx.rs` in `jdx/mise`, read at mise 2026.12.0).
