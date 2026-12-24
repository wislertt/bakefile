# Deploy

`bake bd` builds and deploys, `bake deploy` uploads a built version to the Space's registry, and `bake check-deploy` checks the registry has it. A verify run never publishes.

## Sub-features

- `deploy-auth` fails as an auth failure when the registry rejects the token, so a token reaches the tool.
- `deploy-plan` lists the build and deploy steps without running them.

## How to get to it (user POV)

- `bake bd --version <v>`, `bake deploy --version <v>`, `bake check-deploy`.

## Driving it with the sandbox shell

Preconditions:

- The Doctor passes in `$RUN/leetcode-py`.

- **Plan.** Run `bake bd --plan`. Exit code `0`; the plan lists `clean-dist` and `uv-build` under `build`, `dist-has-version`, `uv-publish` and `record-event` under `deploy:deploy`, and `registry-has-version` under `deploy:settle`, and nothing runs: `git status --short` and `ls dist` are unchanged.

## Gotchas

- Never run `bake bd` or `bake deploy` without `--plan` here: leetcode-py publishes to PyPI. `tests/e2e/registry/` drives the upload against test-pypi and crates.io with a rejected token.
