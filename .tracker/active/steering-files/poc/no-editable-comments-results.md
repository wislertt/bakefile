# Results: 59 template cases

A case is one template as one Space writes it. Columns count failing cases.

| Template                        | Cases | parse | read back | resync | suite | upgrade, defaults | upgrade, locked | upgrade, edited-not-locked | upgrade, no-lock | upgrade, migrated |
| ------------------------------- | ----- | ----- | --------- | ------ | ----- | ----------------- | --------------- | -------------------------- | ---------------- | ----------------- |
| agents.md                       | 2     |       |           |        |       |                   |                 | 2                          | 2                |                   |
| cd.yml                          | 8     |       | 8         |        | 8     |                   |                 | 8                          | 8                |                   |
| ci.yml                          | 11    |       | 11        |        | 11    |                   |                 | 11                         | 11               |                   |
| coding-standards.md             | 1     |       |           |        |       |                   |                 | 1                          | 1                |                   |
| contributing.md                 | 3     |       |           |        |       |                   |                 | 3                          | 3                |                   |
| domain.md                       | 1     |       |           |        |       |                   |                 |                            |                  |                   |
| gitignore                       | 1     |       | 1         |        |       |                   |                 | 1                          | 1                |                   |
| gitkeep                         | 4     |       |           |        |       |                   |                 |                            |                  |                   |
| glossary-map.md                 | 1     |       |           |        |       |                   |                 | 1                          | 1                |                   |
| lint.yml                        | 7     |       | 7         |        | 7     |                   |                 | 7                          | 7                |                   |
| local-markdown-issue-tracker.md | 1     |       |           |        |       |                   |                 |                            |                  |                   |
| local-markdown-triage-labels.md | 1     |       |           |        |       |                   |                 |                            |                  |                   |
| oxfmt-config.ts                 | 1     |       |           |        | 1     |                   |                 | 1                          | 1                |                   |
| pre-commit-config.yaml          | 2     | 2     |           |        |       |                   |                 |                            |                  |                   |
| publish.yml                     | 1     |       | 1         |        | 1     |                   |                 | 1                          | 1                |                   |
| releaserc.mjs                   | 1     |       |           |        |       |                   |                 | 1                          | 1                |                   |
| renovate.json5                  | 1     | 1     |           |        |       |                   |                 |                            |                  |                   |
| security.yml                    | 1     |       | 1         |        | 1     |                   |                 | 1                          | 1                |                   |
| semantic-pull-request.yml       | 1     |       | 1         |        | 1     |                   |                 | 1                          | 1                |                   |
| shared-glossary.md              | 1     |       |           |        |       |                   |                 |                            |                  |                   |
| steering.md                     | 2     |       |           |        |       |                   |                 | 2                          | 2                |                   |
| test.yml                        | 7     |       | 7         |        | 7     |                   |                 | 7                          | 7                |                   |

## Reasons, per template

### agents.md

- upgrade, edited-not-locked (2 of 2 cases): synced, but the old comment line is now repo text inside block ['body', 'intro']
- upgrade, no-lock (2 of 2 cases): synced, but the old comment line is now repo text inside block ['body', 'intro']

### cd.yml

- read back, concurrency (blank) (8 of 8 cases): reads back, but the split is ambiguous
- read back, events (blank) (8 of 8 cases): read back into other blocks: ['concurrency', 'events', 'permissions']
- read back, permissions (blank) (8 of 8 cases): read back into other blocks: ['concurrency', 'permissions']
- suite (1 of 8 cases): oxfmt --check fails on the written file, it wants: '-'
- suite (7 of 8 cases): oxfmt --check fails on the written file, it wants: '-' / '-'
- upgrade, edited-not-locked (8 of 8 cases): sync stops at the first old comment line: expected ' uses: wislertt/zerv/.github/workflows/shared-semantic-release.yml@22b15cf3c1e426374174b84f4545feeef4bd402e # v0.8.47', but line 33 i
- upgrade, no-lock (8 of 8 cases): sync stops at the first old comment line: expected ' uses: wislertt/zerv/.github/workflows/shared-semantic-release.yml@22b15cf3c1e426374174b84f4545feeef4bd402e # v0.8.47', but line 33 i

### ci.yml

- read back, concurrency (blank) (11 of 11 cases): reads back, but the split is ambiguous
- read back, events (blank) (11 of 11 cases): read back into other blocks: ['concurrency', 'events', 'permissions']
- read back, permissions (blank) (11 of 11 cases): read back into other blocks: ['concurrency', 'permissions']
- suite (2 of 11 cases): oxfmt --check fails on the written file, it wants: '-'
- suite (9 of 11 cases): oxfmt --check fails on the written file, it wants: '-' / '-'
- upgrade, edited-not-locked (10 of 11 cases): sync stops at the first old comment line: expected ' uses: wislertt/zerv/.github/workflows/shared-check-pr-label-and-branch.yml@22b15cf3c1e426374174b84f4545feeef4bd402e # v0.8.47', but
- upgrade, edited-not-locked (1 of 11 cases): sync stops at the first old comment line: expected ' uses: wislertt/zerv/.github/workflows/shared-zerv-versioning.yml@22b15cf3c1e426374174b84f4545feeef4bd402e # v0.8.47', but line 27 is
- upgrade, no-lock (10 of 11 cases): sync stops at the first old comment line: expected ' uses: wislertt/zerv/.github/workflows/shared-check-pr-label-and-branch.yml@22b15cf3c1e426374174b84f4545feeef4bd402e # v0.8.47', but
- upgrade, no-lock (1 of 11 cases): sync stops at the first old comment line: expected ' uses: wislertt/zerv/.github/workflows/shared-zerv-versioning.yml@22b15cf3c1e426374174b84f4545feeef4bd402e # v0.8.47', but line 27 is

### coding-standards.md

- upgrade, edited-not-locked (1 of 1 cases): synced, but the old comment line is now repo text inside block ['body']
- upgrade, no-lock (1 of 1 cases): synced, but the old comment line is now repo text inside block ['body']

### contributing.md

- upgrade, edited-not-locked (3 of 3 cases): synced, but the old comment line is now repo text inside block ['repo']
- upgrade, no-lock (3 of 3 cases): synced, but the old comment line is now repo text inside block ['repo']

### gitignore

- read back, repo (blank) (1 of 1 cases): reads back, but the split is ambiguous
- upgrade, edited-not-locked (1 of 1 cases): synced, but the old comment line is now repo text inside block ['repo']
- upgrade, no-lock (1 of 1 cases): synced, but the old comment line is now repo text inside block ['repo']

### glossary-map.md

- upgrade, edited-not-locked (1 of 1 cases): synced, but the old comment line is now repo text inside block ['repo']
- upgrade, no-lock (1 of 1 cases): synced, but the old comment line is now repo text inside block ['repo']

### lint.yml

- read back, concurrency (blank) (7 of 7 cases): reads back, but the split is ambiguous
- read back, jobs (blank) (7 of 7 cases): reads back, but the split is ambiguous
- read back, lint_steps (blank) (7 of 7 cases): read back into other blocks: ['jobs', 'lint_steps']
- read back, permissions (blank) (7 of 7 cases): read back into other blocks: ['concurrency', 'permissions']
- suite (7 of 7 cases): oxfmt --check fails on the written file, it wants: '-' / '-'
- upgrade, edited-not-locked (7 of 7 cases): sync stops at the first old comment line: expected ' uses: actions/checkout@3d3c42e5aac5ba805825da76410c181273ba90b1 # v7.0.1', but line 26 is ' # (editable) pin'
- upgrade, no-lock (7 of 7 cases): sync stops at the first old comment line: expected ' uses: actions/checkout@3d3c42e5aac5ba805825da76410c181273ba90b1 # v7.0.1', but line 26 is ' # (editable) pin'

### oxfmt-config.ts

- suite (1 of 1 cases): oxfmt --check fails on the written file, it wants: - ignorePatterns: [ / - ], / + ignorePatterns: [],
- upgrade, edited-not-locked (1 of 1 cases): synced, but the old comment line is now repo text inside block ['ignore', 'repo']
- upgrade, no-lock (1 of 1 cases): synced, but the old comment line is now repo text inside block ['ignore', 'repo']

### pre-commit-config.yaml

- parse (2 of 2 cases): template bakelib.spaces.git_hooks:pre-commit-config.yaml: editable block 'repo' needs fixed text between it and the editable block 'lint_options' before it

### publish.yml

- read back, concurrency (blank) (1 of 1 cases): reads back, but the split is ambiguous
- read back, jobs (blank) (1 of 1 cases): reads back, but the split is ambiguous
- read back, permissions (blank) (1 of 1 cases): read back into other blocks: ['concurrency', 'permissions']
- read back, publish_steps (blank) (1 of 1 cases): read back into other blocks: ['jobs', 'publish_steps']
- suite (1 of 1 cases): oxfmt --check fails on the written file, it wants: '-' / '-'
- upgrade, edited-not-locked (1 of 1 cases): sync stops at the first old comment line: expected ' uses: actions/checkout@3d3c42e5aac5ba805825da76410c181273ba90b1 # v7.0.1', but line 48 is ' # (editable) pin'
- upgrade, no-lock (1 of 1 cases): sync stops at the first old comment line: expected ' uses: actions/checkout@3d3c42e5aac5ba805825da76410c181273ba90b1 # v7.0.1', but line 48 is ' # (editable) pin'

### releaserc.mjs

- upgrade, edited-not-locked (1 of 1 cases): synced, but the old comment line is now repo text inside block ['repo']
- upgrade, no-lock (1 of 1 cases): synced, but the old comment line is now repo text inside block ['repo']

### renovate.json5

- parse (1 of 1 cases): template bakelib.spaces.misc:renovate.json5: editable block 'repo' needs fixed text between it and the editable block 'extends' before it

### security.yml

- read back, concurrency (blank) (1 of 1 cases): reads back, but the split is ambiguous
- read back, events (blank) (1 of 1 cases): read back into other blocks: ['concurrency', 'events', 'permissions']
- read back, gitleaks_env (blank) (1 of 1 cases): read back into other blocks: ['gitleaks_env', 'gitleaks_steps', 'jobs']
- read back, gitleaks_steps (blank) (1 of 1 cases): read back into other blocks: ['gitleaks_steps', 'jobs']
- read back, jobs (blank) (1 of 1 cases): reads back, but the split is ambiguous
- read back, permissions (blank) (1 of 1 cases): read back into other blocks: ['concurrency', 'permissions']
- read back, trivy_scan_steps (blank) (1 of 1 cases): reads back, but the split is ambiguous
- read back, trivy_scan_with (blank) (1 of 1 cases): read back into other blocks: ['trivy_scan_steps', 'trivy_scan_with']
- suite (1 of 1 cases): oxfmt --check fails on the written file, it wants: '-' / '-'
- upgrade, edited-not-locked (1 of 1 cases): sync stops at the first old comment line: expected ' uses: actions/checkout@3d3c42e5aac5ba805825da76410c181273ba90b1 # v7.0.1', but line 29 is ' # (editable) pin'
- upgrade, no-lock (1 of 1 cases): sync stops at the first old comment line: expected ' uses: actions/checkout@3d3c42e5aac5ba805825da76410c181273ba90b1 # v7.0.1', but line 29 is ' # (editable) pin'

### semantic-pull-request.yml

- read back, concurrency (blank) (1 of 1 cases): reads back, but the split is ambiguous
- read back, events (blank) (1 of 1 cases): read back into other blocks: ['concurrency', 'events', 'permissions']
- read back, jobs (blank) (1 of 1 cases): reads back, but the split is ambiguous
- read back, permissions (blank) (1 of 1 cases): read back into other blocks: ['concurrency', 'permissions']
- read back, semantic_pull_request_steps (blank) (1 of 1 cases): read back into other blocks: ['jobs', 'semantic_pull_request_steps']
- suite (1 of 1 cases): oxfmt --check fails on the written file, it wants: '-' / '-'
- upgrade, edited-not-locked (1 of 1 cases): sync stops at the first old comment line: expected ' uses: amannn/action-semantic-pull-request@66e72920af32222769c386d81f89656ebcb6d6d5 # v6.1.4', but line 28 is ' #
- upgrade, no-lock (1 of 1 cases): sync stops at the first old comment line: expected ' uses: amannn/action-semantic-pull-request@66e72920af32222769c386d81f89656ebcb6d6d5 # v6.1.4', but line 28 is ' #

### steering.md

- upgrade, edited-not-locked (2 of 2 cases): synced, but the old comment line is now repo text inside block ['repo']
- upgrade, no-lock (2 of 2 cases): synced, but the old comment line is now repo text inside block ['repo']

### test.yml

- read back, concurrency (blank) (7 of 7 cases): reads back, but the split is ambiguous
- read back, jobs (blank) (7 of 7 cases): reads back, but the split is ambiguous
- read back, permissions (blank) (7 of 7 cases): read back into other blocks: ['concurrency', 'permissions']
- read back, test_steps (blank) (7 of 7 cases): read back into other blocks: ['jobs', 'test_steps']
- suite (7 of 7 cases): oxfmt --check fails on the written file, it wants: '-' / '-'
- upgrade, edited-not-locked (4 of 7 cases): sync stops at the first old comment line: expected ' default: "['3.11', '3.12', '3.13', '3.14', '3.15']"', but line 9 is ' default: "['3.11', '3.12', '3.13', '3.1
- upgrade, edited-not-locked (3 of 7 cases): sync stops at the first old comment line: expected ' os: [ubuntu-latest, windows-latest, macos-latest]', but line 25 is ' os: [ubuntu-latest, windows-latest, maco
- upgrade, no-lock (4 of 7 cases): sync stops at the first old comment line: expected ' default: "['3.11', '3.12', '3.13', '3.14', '3.15']"', but line 9 is ' default: "['3.11', '3.12', '3.13', '3.1
- upgrade, no-lock (3 of 7 cases): sync stops at the first old comment line: expected ' os: [ubuntu-latest, windows-latest, macos-latest]', but line 25 is ' os: [ubuntu-latest, windows-latest, maco

## What a reader loses, per case

| Case                                                                                  | Comment lines | Blocks | Empty by default | Inline (of which pins) |
| ------------------------------------------------------------------------------------- | ------------- | ------ | ---------------- | ---------------------- |
| factories/managed/agents.md                                                           | 2             | 2      | 0                | 0 (0)                  |
| factories/managed/agents.md@LocalMarkdownFactory                                      | 2             | 2      | 0                | 0 (0)                  |
| factories/managed/coding-standards.md                                                 | 1             | 1      | 0                | 0 (0)                  |
| factories/managed/contributing.md                                                     | 1             | 1      | 0                | 0 (0)                  |
| factories/managed/contributing.md@LocalMarkdownFactory                                | 1             | 1      | 0                | 0 (0)                  |
| factories/managed/contributing.md@ZervFlowLocalMarkdownFactory                        | 1             | 1      | 0                | 0 (0)                  |
| factories/managed/domain.md                                                           | 0             | 0      | 0                | 0 (0)                  |
| factories/managed/gitkeep                                                             | 0             | 0      | 0                | 0 (0)                  |
| factories/managed/gitkeep                                                             | 0             | 0      | 0                | 0 (0)                  |
| factories/managed/gitkeep                                                             | 0             | 0      | 0                | 0 (0)                  |
| factories/managed/gitkeep                                                             | 0             | 0      | 0                | 0 (0)                  |
| factories/managed/glossary-map.md                                                     | 1             | 1      | 0                | 0 (0)                  |
| factories/managed/shared-glossary.md@BaseFactory                                      | 0             | 0      | 0                | 0 (0)                  |
| factories/managed/steering.md@BaseFactory                                             | 1             | 1      | 0                | 0 (0)                  |
| factories/managed/steering.md@LocalMarkdownFactory                                    | 1             | 1      | 0                | 0 (0)                  |
| factories/tracker/managed/local-markdown-issue-tracker.md@LocalMarkdownTrackerFactory | 0             | 0      | 0                | 0 (0)                  |
| factories/tracker/managed/local-markdown-triage-labels.md                             | 0             | 0      | 0                | 0 (0)                  |
| spaces/base/managed/gitignore                                                         | 1             | 1      | 1                | 0 (0)                  |
| spaces/base/managed/oxfmt-config.ts                                                   | 2             | 2      | 2                | 0 (0)                  |
| spaces/github_actions/managed/cd.yml@ZervFlowBunSpace                                 | 8             | 8      | 2                | 3 (3)                  |
| spaces/github_actions/managed/cd.yml@ZervFlowGitHubActionsSpace                       | 7             | 7      | 1                | 3 (3)                  |
| spaces/github_actions/managed/cd.yml@ZervFlowNpmSpace                                 | 8             | 8      | 2                | 3 (3)                  |
| spaces/github_actions/managed/cd.yml@ZervFlowPythonBunSpace                           | 8             | 8      | 2                | 3 (3)                  |
| spaces/github_actions/managed/cd.yml@ZervFlowPythonLibSpace                           | 9             | 9      | 3                | 3 (3)                  |
| spaces/github_actions/managed/cd.yml@ZervFlowPythonNoSonarSpace                       | 8             | 8      | 2                | 3 (3)                  |
| spaces/github_actions/managed/cd.yml@ZervFlowPythonSpace                              | 8             | 8      | 2                | 3 (3)                  |
| spaces/github_actions/managed/cd.yml@ZervFlowRustSpace                                | 8             | 8      | 2                | 3 (3)                  |
| spaces/github_actions/managed/ci.yml@ZervFlowBunSpace                                 | 8             | 8      | 2                | 3 (3)                  |
| spaces/github_actions/managed/ci.yml@ZervFlowGatesSpace                               | 11            | 11     | 3                | 5 (5)                  |
| spaces/github_actions/managed/ci.yml@ZervFlowGitHubActionsSpace                       | 7             | 7      | 1                | 3 (3)                  |
| spaces/github_actions/managed/ci.yml@ZervFlowMinimalSpace                             | 5             | 5      | 1                | 1 (1)                  |
| spaces/github_actions/managed/ci.yml@ZervFlowNpmSpace                                 | 8             | 8      | 2                | 3 (3)                  |
| spaces/github_actions/managed/ci.yml@ZervFlowPythonBunSpace                           | 8             | 8      | 2                | 3 (3)                  |
| spaces/github_actions/managed/ci.yml@ZervFlowPythonLibSpace                           | 8             | 8      | 2                | 3 (3)                  |
| spaces/github_actions/managed/ci.yml@ZervFlowPythonNoSonarSpace                       | 8             | 8      | 2                | 3 (3)                  |
| spaces/github_actions/managed/ci.yml@ZervFlowPythonSpace                              | 8             | 8      | 2                | 3 (3)                  |
| spaces/github_actions/managed/ci.yml@ZervFlowRustSpace                                | 8             | 8      | 2                | 3 (3)                  |
| spaces/github_actions/managed/ci.yml@ZervFlowStepsSpace                               | 11            | 11     | 3                | 5 (5)                  |
| spaces/github_actions/managed/lint.yml@ZervFlowBunSpace                               | 9             | 9      | 3                | 5 (3)                  |
| spaces/github_actions/managed/lint.yml@ZervFlowNpmSpace                               | 9             | 9      | 3                | 5 (3)                  |
| spaces/github_actions/managed/lint.yml@ZervFlowPythonBunSpace                         | 9             | 9      | 3                | 5 (3)                  |
| spaces/github_actions/managed/lint.yml@ZervFlowPythonLibSpace                         | 9             | 9      | 3                | 5 (3)                  |
| spaces/github_actions/managed/lint.yml@ZervFlowPythonPreCommitSpace                   | 10            | 10     | 3                | 6 (4)                  |
| spaces/github_actions/managed/lint.yml@ZervFlowPythonSpace                            | 9             | 9      | 3                | 5 (3)                  |
| spaces/github_actions/managed/lint.yml@ZervFlowRustSpace                              | 9             | 9      | 3                | 5 (3)                  |
| spaces/github_actions/managed/publish.yml@ZervFlowPythonLibSpace                      | 8             | 8      | 3                | 4 (2)                  |
| spaces/github_actions/managed/releaserc.mjs                                           | 1             | 1      | 1                | 0 (0)                  |
| spaces/github_actions/managed/security.yml                                            | 16            | 16     | 4                | 8 (4)                  |
| spaces/github_actions/managed/semantic-pull-request.yml                               | 8             | 8      | 2                | 3 (1)                  |
| spaces/github_actions/managed/test.yml@ZervFlowBunSpace                               | 10            | 10     | 3                | 6 (3)                  |
| spaces/github_actions/managed/test.yml@ZervFlowNpmSpace                               | 10            | 10     | 3                | 6 (3)                  |
| spaces/github_actions/managed/test.yml@ZervFlowPythonBunSpace                         | 14            | 14     | 3                | 10 (5)                 |
| spaces/github_actions/managed/test.yml@ZervFlowPythonLibSpace                         | 14            | 14     | 3                | 10 (5)                 |
| spaces/github_actions/managed/test.yml@ZervFlowPythonNoSonarSpace                     | 12            | 12     | 3                | 8 (4)                  |
| spaces/github_actions/managed/test.yml@ZervFlowPythonSpace                            | 14            | 14     | 3                | 10 (5)                 |
| spaces/github_actions/managed/test.yml@ZervFlowRustSpace                              | 10            | 10     | 3                | 6 (3)                  |

## An edit outside a block, lint.yml

- with comments, line 2 changed:
  .github/workflows/lint.yml: expected 'name: lint', but line 2 is 'name: lint edited'; the file changed since bake.lock was written. If bakefile was upgraded since, reinstall the previous bakefile and run `bake mc lock` first; or run `bake mc sync --force` to overwrite it (git diff shows what is dropped), or to keep it as is, call `.detach()` on its entry in `_get_managed_files()` in bakefile.py
  nothing written
- without comments, line 2 changed:
  .github/workflows/lint.yml: expected 'name: lint', but line 2 is 'name: lint edited'; the file changed since bake.lock was written. If bakefile was upgraded since, reinstall the previous bakefile and run `bake mc lock` first; or run `bake mc sync --force` to overwrite it (git diff shows what is dropped), or to keep it as is, call `.detach()` on its entry in `_get_managed_files()` in bakefile.py
  nothing written

## Only the first line reworded, comments kept, lint.yml

- locked: syncs, block content kept
- edited-not-locked: .github/workflows/lint.yml: managed header missing on a file bake.lock manages; run `bake mc sync --force` to overwrite it (git diff shows what is dropped)
- no-lock: .github/workflows/lint.yml: exists without the managed header; run `bake mc sync --force` to overwrite it (git diff shows what is dropped), or to keep it as is, call `.detach()` on its entry in `_get_managed_files()` in bakefile.py

## Block lines a new error message could name, lint.yml without comments

- lines 7-8 (permissions)
- new lines after line 9 (concurrency, empty)
- line 18, after `runs-on:` (lint_runs_on)
- line 19, after `timeout-minutes:` (lint_timeout)
- line 22, after `uses: actions/checkout@` (pin_lint_actions_checkout)
- line 25, after `uses: jdx/mise-action@` (pin_lint_jdx_mise_action)
- line 31, after `uses: actions/cache@` (pin_lint_actions_cache)
- new lines after line 46 (lint_steps, empty)
- new lines after line 47 (jobs, empty)

## lint.yml without comments

```yaml
# managed by bakefile; edit only the parts marked "editable"
name: lint

on:
    workflow_call:

permissions:
    contents: read

defaults:
    run:
        shell: bash

jobs:
    lint:
        name: lint
        runs-on: ubuntu-latest
        timeout-minutes: 30
        steps:
            - name: checkout
              uses: actions/checkout@3d3c42e5aac5ba805825da76410c181273ba90b1 # v7.0.1

            - name: setup-mise
              uses: jdx/mise-action@7e2b3c3d1450331892809a84e22e30e3f52c1e92 # v5.5.0

            - name: cache-deps
              env:
                  CACHE_KEY_PREFIX: deps-${{ github.workflow }}-${{ github.job }}-${{ runner.os }}
                  CACHE_KEY_DEPS: ${{ hashFiles('Cargo.lock') }}
              uses: actions/cache@55cc8345863c7cc4c66a329aec7e433d2d1c52a9 # v6.1.0
              with:
                  path: |
                      target
                      ~/.cargo/git/db
                      ~/.cargo/registry/cache
                      ~/.cargo/registry/index
                  key: ${{ env.CACHE_KEY_PREFIX }}-${{ env.CACHE_KEY_DEPS }}-${{ github.run_id }}-${{ github.run_attempt }}
                  restore-keys: |
                      ${{ env.CACHE_KEY_PREFIX }}-${{ env.CACHE_KEY_DEPS }}-${{ github.run_id }}-
                      ${{ env.CACHE_KEY_PREFIX }}-${{ env.CACHE_KEY_DEPS }}-
                      ${{ env.CACHE_KEY_PREFIX }}-

            - name: run-lint
              run: bake lint --all-tiers
```
