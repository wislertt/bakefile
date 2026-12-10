# Results: 59 template cases, only the inline and pin comments removed

Output of `uv run python .tracker/active/steering-files/poc/no_editable_comments.py inline-and-pins`, run before ticket 20 changed the engine and the templates.

A case is one template as one Space writes it. Columns count failing cases.

| Template                        | Cases | parse | read back | resync | suite | upgrade, defaults | upgrade, locked | upgrade, edited-not-locked | upgrade, no-lock | upgrade, migrated |
| ------------------------------- | ----- | ----- | --------- | ------ | ----- | ----------------- | --------------- | -------------------------- | ---------------- | ----------------- |
| agents.md                       | 2     |       |           |        |       |                   |                 |                            |                  |                   |
| cd.yml                          | 8     |       |           |        |       |                   |                 | 8                          | 8                |                   |
| ci.yml                          | 11    |       |           |        |       |                   |                 | 11                         | 11               |                   |
| coding-standards.md             | 1     |       |           |        |       |                   |                 |                            |                  |                   |
| contributing.md                 | 3     |       |           |        |       |                   |                 |                            |                  |                   |
| domain.md                       | 1     |       |           |        |       |                   |                 |                            |                  |                   |
| gitignore                       | 1     |       |           |        |       |                   |                 |                            |                  |                   |
| gitkeep                         | 4     |       |           |        |       |                   |                 |                            |                  |                   |
| glossary-map.md                 | 1     |       |           |        |       |                   |                 |                            |                  |                   |
| lint.yml                        | 7     |       |           |        |       |                   |                 | 7                          | 7                |                   |
| local-markdown-issue-tracker.md | 1     |       |           |        |       |                   |                 |                            |                  |                   |
| local-markdown-triage-labels.md | 1     |       |           |        |       |                   |                 |                            |                  |                   |
| oxfmt-config.ts                 | 1     |       |           |        |       |                   |                 |                            |                  |                   |
| pre-commit-config.yaml          | 2     |       |           |        |       |                   |                 | 2                          | 2                |                   |
| publish.yml                     | 1     |       |           |        |       |                   |                 | 1                          | 1                |                   |
| releaserc.mjs                   | 1     |       |           |        |       |                   |                 |                            |                  |                   |
| renovate.json5                  | 1     |       |           |        |       |                   |                 |                            |                  |                   |
| security.yml                    | 1     |       |           |        |       |                   |                 | 1                          | 1                |                   |
| semantic-pull-request.yml       | 1     |       |           |        |       |                   |                 | 1                          | 1                |                   |
| shared-glossary.md              | 1     |       |           |        |       |                   |                 |                            |                  |                   |
| steering.md                     | 2     |       |           |        |       |                   |                 |                            |                  |                   |
| test.yml                        | 7     |       |           |        |       |                   |                 | 7                          | 7                |                   |

## Reasons, per template

### cd.yml

- upgrade, edited-not-locked (8 of 8 cases): sync stops at the first old comment line: expected ' uses: wislertt/zerv/.github/workflows/shared-semantic-release.yml@22b15cf3c1e426374174b84f4545feeef4bd402e # v0.8.47', but line 33 i
- upgrade, no-lock (8 of 8 cases): sync stops at the first old comment line: expected ' uses: wislertt/zerv/.github/workflows/shared-semantic-release.yml@22b15cf3c1e426374174b84f4545feeef4bd402e # v0.8.47', but line 33 i

### ci.yml

- upgrade, edited-not-locked (10 of 11 cases): sync stops at the first old comment line: expected ' uses: wislertt/zerv/.github/workflows/shared-check-pr-label-and-branch.yml@22b15cf3c1e426374174b84f4545feeef4bd402e # v0.8.47', but
- upgrade, edited-not-locked (1 of 11 cases): sync stops at the first old comment line: expected ' uses: wislertt/zerv/.github/workflows/shared-zerv-versioning.yml@22b15cf3c1e426374174b84f4545feeef4bd402e # v0.8.47', but line 27 is
- upgrade, no-lock (10 of 11 cases): sync stops at the first old comment line: expected ' uses: wislertt/zerv/.github/workflows/shared-check-pr-label-and-branch.yml@22b15cf3c1e426374174b84f4545feeef4bd402e # v0.8.47', but
- upgrade, no-lock (1 of 11 cases): sync stops at the first old comment line: expected ' uses: wislertt/zerv/.github/workflows/shared-zerv-versioning.yml@22b15cf3c1e426374174b84f4545feeef4bd402e # v0.8.47', but line 27 is

### lint.yml

- upgrade, edited-not-locked (7 of 7 cases): sync stops at the first old comment line: expected ' uses: actions/checkout@3d3c42e5aac5ba805825da76410c181273ba90b1 # v7.0.1', but line 26 is ' # (editable) pin'
- upgrade, no-lock (7 of 7 cases): sync stops at the first old comment line: expected ' uses: actions/checkout@3d3c42e5aac5ba805825da76410c181273ba90b1 # v7.0.1', but line 26 is ' # (editable) pin'.
  Th

### pre-commit-config.yaml

- upgrade, edited-not-locked (2 of 2 cases): sync stops at the first old comment line: expected ' rev: v6.0.0', but line 6 is ' # (editable) pin'
- upgrade, no-lock (1 of 2 cases): sync stops at the first old comment line: expected ' rev: v6.0.0', but line 6 is ' # (editable) pin'.
  The 3 of its 10 editable blocks nearest that line, by line of the file as bake w
- upgrade, no-lock (1 of 2 cases): sync stops at the first old comment line: expected ' rev: v6.0.0', but line 6 is ' # (editable) pin'.
  The 3 of its 11 editable blocks nearest that line, by line of the file as bake w

### publish.yml

- upgrade, edited-not-locked (1 of 1 cases): sync stops at the first old comment line: expected ' uses: actions/checkout@3d3c42e5aac5ba805825da76410c181273ba90b1 # v7.0.1', but line 48 is ' # (editable) pin'
- upgrade, no-lock (1 of 1 cases): sync stops at the first old comment line: expected ' uses: actions/checkout@3d3c42e5aac5ba805825da76410c181273ba90b1 # v7.0.1', but line 48 is ' # (editable) pin'.
  Th

### security.yml

- upgrade, edited-not-locked (1 of 1 cases): sync stops at the first old comment line: expected ' uses: actions/checkout@3d3c42e5aac5ba805825da76410c181273ba90b1 # v7.0.1', but line 29 is ' # (editable) pin'
- upgrade, no-lock (1 of 1 cases): sync stops at the first old comment line: expected ' uses: actions/checkout@3d3c42e5aac5ba805825da76410c181273ba90b1 # v7.0.1', but line 29 is ' # (editable) pin'.
  Th

### semantic-pull-request.yml

- upgrade, edited-not-locked (1 of 1 cases): sync stops at the first old comment line: expected ' uses: amannn/action-semantic-pull-request@66e72920af32222769c386d81f89656ebcb6d6d5 # v6.1.4', but line 28 is ' #
- upgrade, no-lock (1 of 1 cases): sync stops at the first old comment line: expected ' uses: amannn/action-semantic-pull-request@66e72920af32222769c386d81f89656ebcb6d6d5 # v6.1.4', but line 28 is ' #

### test.yml

- upgrade, edited-not-locked (4 of 7 cases): sync stops at the first old comment line: expected ' default: "['3.11', '3.12', '3.13', '3.14', '3.15']"', but line 9 is ' default: "['3.11', '3.12', '3.13', '3.1
- upgrade, edited-not-locked (3 of 7 cases): sync stops at the first old comment line: expected ' os: [ubuntu-latest, windows-latest, macos-latest]', but line 25 is ' os: [ubuntu-latest, windows-latest, maco
- upgrade, no-lock (4 of 7 cases): sync stops at the first old comment line: expected ' default: "['3.11', '3.12', '3.13', '3.14', '3.15']"', but line 9 is ' default: "['3.11', '3.12', '3.13', '3.1
- upgrade, no-lock (3 of 7 cases): sync stops at the first old comment line: expected ' os: [ubuntu-latest, windows-latest, macos-latest]', but line 25 is ' os: [ubuntu-latest, windows-latest, maco
