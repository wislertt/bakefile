# Deploy

`bake bd` builds and deploys, `bake deploy` uploads a built version to the Space's registry, and `bake check-deploy` checks the registry has it. A verify run never publishes.

## Sub-features

- `deploy-auth` fails as an auth failure when the registry rejects the token, so a token reaches the tool.
- `deploy-plan` lists the build and deploy steps without running them, and what each tier of `deploy` selects.

## How to get to it (user POV)

- `bake bd --version <v>`, `bake deploy --version <v>`, `bake check-deploy`.

## Driving it with the sandbox shell

Preconditions:

- The Doctor passes in `$RUN/leetcode-py`.

- **Plan.** Run `bake bd --plan`. Exit code `0`; the plan lists `clean-dist` and `uv-build` under `build`, `dist-has-version` under `deploy:pre-deploy`, `uv-publish` under `deploy:deploy`, and `record-event` then `registry-has-version` under `deploy:post-deploy`, and nothing runs: `git status --short` and `ls dist` are unchanged.
- **Tiers.** Run `bake deploy --registry pypi --version 9.0.0 --plan` with each `--tier`. Exit code `0`; `pre-deploy` selects `dist-has-version`, `deploy` selects `dist-has-version`, `uv-publish` and `record-event`, and `post-deploy` selects `record-event` and `registry-has-version`. With `-f` only `registry-has-version` is left out.

## Gotchas

- Never run `bake bd` or `bake deploy` without `--plan` here: leetcode-py publishes to PyPI. `tests/e2e/registry/` drives the upload against test-pypi and crates.io with a rejected token.
