# One release-age delay for every updater

Status: needs-triage

Promoted on 2026-12-16 from the backlog item `release-age-delay`, after a grilling the same day. Waiting for the maintainer's review, then tickets. Build it after the `fix/lint-rerun-and-small-fixes` branch merges, because both touch `PythonSpace` and the GitHub Actions Space.

## Problem Statement

A malicious version of a package is often pulled within days, and a release can be partial (zerv 0.8.48 was). bakelib protects one updater only: `actions-up` waits 3 days (`ACTIONS_UP_MIN_AGE_DAYS`). uv, npm, bun, cargo and Renovate take a release the moment it is published, and mise has its own 24-hour default. In agent-home the two rules disagreed: `bake update` locked bakefile 0.0.114 while mise stayed on 0.0.112.

## Solution

A repo sets one number in its bakebook:

```python
release_age_days = 1
```

bake writes it into the config file of each tool the repo uses, in that tool's own unit. The delay then also holds when a person or an agent runs `uv add`, `npm install` or `cargo add` by hand, not only in `bake update`. A repo that does not set it sees no change.

## Decisions (maintainer, 2026-12-16)

1. **Opt-in.** Unset by default. Unset, every updater behaves as today, including the 3-day wait of `actions-up`.
2. **1 day** is the value the docs show and the maintainer's repos use.
3. **In config files**, not as flags on `bake update`.
4. **bake writes the delay and never an exemption.** An exemption (`exclude-newer-package` in uv) is the repo's own hand edit. No package is exempt by default, `bakefile` included.
5. **An existing value is never overwritten.** `bake lint` fails when a file's value differs from the setting, and names the file and both values.

## Implementation Decisions

- The setting is `release_age_days: ClassVar[int | None] = None` on the base Space, so one attribute serves every Space a repo combines.
- Set, it also replaces the 3 days of `actions-up`, in `bake update` and in action pin bumps. With 1, GitHub Actions wait less than today; the docs say so.
- What each tool gets:

    | Tool     | File                                                     | Line for 1 day                                    |
    | -------- | -------------------------------------------------------- | ------------------------------------------------- |
    | uv       | `pyproject.toml` at the uv root                          | `[tool.uv]` `exclude-newer = "1 day"`             |
    | uv       | the PEP 723 block of `bakefile.py`                       | the same table, as comments                       |
    | npm      | `.npmrc` in the Project folder                           | `min-release-age=1` (days)                        |
    | bun      | `bunfig.toml` in the Project folder                      | `[install]` `minimumReleaseAge = 86400` (seconds) |
    | cargo    | `.cargo/config.toml` in the Project folder               | `[registry]` `global-min-publish-age = "1 day"`   |
    | mise     | the repo's `mise.toml` or `.mise.toml`, whichever exists | `[settings]` `minimum_release_age = "1d"`         |
    | Renovate | `.github/renovate.json5`, through its managed template   | `minimumReleaseAge: "1 day"`                      |

- Each Space writes only its own tool's file. Only the Space for the package manager in use writes a Node file.
- The PEP 723 block is edited only when no `pyproject.toml` sits beside `bakefile.py`: uv reads that file's `[tool.uv]` for the script too.
- A `bake setup-dev` step adds a missing line and creates a missing file. It edits TOML with tomlkit and keeps comments and other keys. It re-locks right after, so the lock matches.
- `.npmrc` can hold a registry token, so no message, log or error prints its other lines.
- The lint check runs only when the setting is set. Removing the setting leaves the written lines in place; the docs say to delete them by hand.
- pre-commit is not covered: `pre-commit autoupdate` has no such option. The docs say so.
- `bake update` adds no report of its own on versions held back.

## Checked on 2026-12-16

With uv 0.13.15, npm 11.21.3, bun 1.4.5, cargo 1.100.1 and mise 2026.12.9, in throwaway projects:

- Every line in the table was accepted, except Renovate's, which was not run.
- cargo, npm and bun picked older versions under a long delay. `cargo update` and `npm update` also moved a lock back from versions that were too new.
- In a script beside a `pyproject.toml`: with no `[tool.uv]` of its own it took that file's delay; with its own delay, that won, but the exemptions of `pyproject.toml` still applied.
- Exempting a package does not exempt its dependencies: with a 60-day delay and `bakefile` exempt, uv chose 0.0.103, not the latest 0.0.122. Dependencies that were still too new are the likely cause.

## Testing Decisions

- Per tool: the line is added to a missing file, to a file with other content, and not at all when a value exists. A second run changes nothing.
- Unset: no file changes, and the `actions-up` command is the same as today.
- The lint check passes on an equal value, fails on a different one, and fails on a missing one.
- The PEP 723 case with and without a `pyproject.toml` beside it.
- By hand before release: one run on zerv, which has Rust, Python and Node Project folders.

## Open for the implementer to check

- What an older cargo, npm or bun does with a key it does not know.
- Whether a plain `uv lock` after the line is added moves any package back, so the docs can say what to expect.
- Whether `toml-sort-pyproject` keeps the result stable.

## Out of Scope

- Writing exemptions.
- Fixing the numbers of a repo's existing config for it.
- A delay for pre-commit hooks.

## After release

Set `release_age_days = 1` in the maintainer's repos. Add the `bakefile` and `zerv-version` exemptions by hand where a new release must arrive at once.
