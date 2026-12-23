# One release-age delay for every updater

Status: ready-for-agent

Promoted on 2026-12-16 from the backlog item `release-age-delay`, after a grilling the same day. Decisions completed by the maintainer on 2026-12-23. Built by one ticket in `issues/`, which also takes over the backlog item `mise-lock-check`.

## Problem Statement

A malicious version of a package is often pulled within days, and a release can be partial (zerv 0.8.48 was). bakelib protects one updater only: `actions-up` waits 3 days (`ACTIONS_UP_MIN_AGE_DAYS`). uv, npm, bun, cargo and Renovate take a release the moment it is published, and mise has its own 24-hour default. In agent-home the two rules disagreed: `bake update` locked bakefile 0.0.114 while mise stayed on 0.0.112.

## Solution

A repo sets one number in its bakebook:

```python
release_age_days = 1  # days
```

bake writes it into the config file of each tool the repo uses, in that tool's own unit. The delay then also holds when a person or an agent runs `uv add`, `npm install` or `cargo add` by hand, not only in `bake update`. A repo that does not set it sees no change.

## Decisions (maintainer, 2026-12-16 and 2026-12-23)

1. **Opt-in.** Unset by default. Unset, every updater behaves as today, including the 3-day wait of `actions-up`.
2. **1 day** is the value the docs show and the maintainer's repos use.
3. **In config files**, not as flags on `bake update`.
4. **No exemptions in bake at all.** bake writes the delay only, and no package is exempt, `bakefile` and `zerv-version` included. A one-off exemption is done with uv, mise or npm directly.
    - **The next `bake update` or `bake lint` must not undo or reject such an update.** See "One-off exemptions" for what each tool allows.
5. **An existing value is never overwritten.** `bake lint` fails when a file's value differs from the setting, and names the file and both values.

## Implementation Decisions

- The setting is `release_age_days: ClassVar[int | None] = None` on the base Space, so one attribute serves every Space a repo combines.
- Set, it also replaces the 3 days of `actions-up`, in `bake update` and in action pin bumps. With 1, GitHub Actions wait less than today; the docs say so.
- What each tool gets:

    | Tool     | File                                                     | Line for 1 day                                    |
    | -------- | -------------------------------------------------------- | ------------------------------------------------- |
    | uv       | `pyproject.toml` at the uv root                          | `[tool.uv]` `exclude-newer = "1 day"`             |
    | uv       | the PEP 723 block of `bakefile.py`                       | the same table, as comments                       |
    | npm      | `.npmrc` at the workspace root                           | `min-release-age=1` (days)                        |
    | bun      | `bunfig.toml` at the workspace root                      | `[install]` `minimumReleaseAge = 86400` (seconds) |
    | cargo    | `.cargo/config.toml` at the workspace root               | `[registry]` `global-min-publish-age = "1 day"`   |
    | mise     | the repo's `mise.toml` or `.mise.toml`, whichever exists | `[settings]` `minimum_release_age = "1d"`         |
    | Renovate | `.github/renovate.json5`, through its managed template   | `minimumReleaseAge: "1 day"`                      |

- npm and bun ignore their config file in a workspace member (checked on 2026-12-23), so its line goes to the workspace root, as for uv. Without a workspace, that is the Project folder.
- cargo reads `.cargo/config.toml` from the folder it runs in and up, not from the crate. With cargo 1.100.1 a line in a member had no effect when cargo ran at the workspace root, and a line at the root held from both folders. So its line goes to the workspace root too.
- Each Space writes only its own tool's file. Only the Space for the package manager in use writes a Node file.
- The PEP 723 block is edited only when no `pyproject.toml` sits beside `bakefile.py`: uv reads that file's `[tool.uv]` for the script too.
- A `bake setup-dev` step adds a missing line and creates a missing file. It edits TOML with tomlkit and keeps comments and other keys. It re-locks right after, so the lock matches.
- `.npmrc` can hold a registry token, so no message, log or error prints its other lines.
- The lint check runs only when the setting is set. Removing the setting leaves the written lines in place; the docs say to delete them by hand.
- pre-commit is not covered: `pre-commit autoupdate` has no such option. The docs say so.
- `bake update` adds no report of its own on versions held back.
- Renovate's line goes in only when the setting is set, through a Template hook in the managed template, so an unset repo's `renovate.json5` does not change.
- **The mise lock is checked after bake writes it.** Under a minimum release age, `mise lock` and `mise upgrade` only warn and exit 0 when a just-published pipx package has no uv graph, and CI cannot install that lock. `mise lock --check` exits 1 on it, reads offline and changes nothing. So `src/bakelib/utils/_mise.py` runs it after `mise lock` and after `mise upgrade`, and the step fails. This holds with the setting unset too, since mise has its own 24-hour default.

## One-off exemptions

Tried on 2026-12-23 with a long delay in the config file, then one package updated past it. "Flag" is the tool's own option or variable for one command; "entry" is a hand-written line in the tool's config file.

| Tool  | Flag, then the tool's plain update                                                              | Entry that survives an update                     |
| ----- | ----------------------------------------------------------------------------------------------- | ------------------------------------------------- |
| mise  | Kept by `mise upgrade`, `mise lock` and `mise lock --check`                                     | Not needed                                        |
| uv    | Undone by `uv lock`, `uv lock --upgrade`, `uv sync` and `uv run`; `uv lock --check` rejects it  | `exclude-newer-package` in `[tool.uv]`            |
| npm   | `npm update` fails with ETARGET on a `^` range, and moves a `*` range back; `npm ci` accepts it | `min-release-age-exclude[]=<package>` in `.npmrc` |
| bun   | Kept on a `^` range, moved back on a `*` range                                                  | `minimumReleaseAgeExcludes` in `bunfig.toml`      |
| cargo | Moved back by `cargo update`; a raised minimum in `Cargo.toml` makes it fail                    | None found                                        |

So for uv and npm the exemption that meets decision 4 is the entry: it is the tool's own setting, written by hand, and bake neither adds, checks nor removes it. Once the version is older than the delay, the entry can go. A uv flag alone cannot last: uv itself undoes it at the next plain `uv run`, before any bake code runs. Making it last would mean bake reading exemptions out of `uv.lock` and passing them on, which decision 4 rules out.

## Checked on 2026-12-16

With uv 0.13.15, npm 11.21.3, bun 1.4.5, cargo 1.100.1 and mise 2026.12.9, in throwaway projects:

- Every line in the table was accepted, except Renovate's, which was not run.
- cargo, npm and bun picked older versions under a long delay. `cargo update` and `npm update` also moved a lock back from versions that were too new.
- In a script beside a `pyproject.toml`: with no `[tool.uv]` of its own it took that file's delay; with its own delay, that won, but the exemptions of `pyproject.toml` still applied.
- Exempting a package does not exempt its dependencies: with a 60-day delay and `bakefile` exempt, uv chose 0.0.103, not the latest 0.0.122. Dependencies that were still too new are the likely cause.

Checked on 2026-12-23 with uv 0.14.0, npm 11.21.3, bun 1.5.0, cargo 1.100.1 and mise 2026.12.15:

- A plain `uv lock` after the line is added moves packages that are too new back.
- An exact pin (`==`) on a version that is too new makes `uv lock` fail, naming `exclude-newer-package` as the way out.
- `mise lock --check` exits 0 on the locks of bakefile and agent-home, and 1 when there is no `mise.lock`. The lock without a graph was not reproduced here; that fact comes from the end-to-end test of 2026-12-20.

- `mise lock --check` passes after a one-off `mise upgrade --minimum-release-age 0d` of a `pipx:` tool. Tried with `pipx:yamllint` under a 900-day delay: 1.35.1 went to 1.38.0, the flag also held for its dependencies, and mise wrote a new uv graph. A plain `mise upgrade` and `mise lock` then kept 1.38.0, and the check still passed. A locked install from that lock was not run.
- mise refuses an untrusted config that has a `[settings]` table, and accepts one with only `[tools]`. So the added line makes `mise lock` fail with "not trusted" where nobody ran `mise trust`.

## Testing Decisions

- Per tool: the line is added to a missing file, to a file with other content, and not at all when a value exists. A second run changes nothing.
- Unset: no file changes, and the `actions-up` command is the same as today.
- The lint check passes on an equal value, fails on a different one, and fails on a missing one.
- The PEP 723 case with and without a `pyproject.toml` beside it.
- An exemption entry in `pyproject.toml` and `.npmrc` survives setup-dev, update and lint unchanged.
- The mise step fails when `mise lock --check` fails, after a lock and after an upgrade.
- By hand before release: one run on zerv, which has Rust, Python and Node Project folders.

## Open for the implementer to check

- What an older cargo, npm or bun does with a key it does not know.
- Whether `toml-sort-pyproject` keeps the result stable.

## Out of Scope

- Writing, reading or forwarding exemptions.
- Fixing the numbers of a repo's existing config for it.
- A delay for pre-commit hooks.

## After release

Set `release_age_days = 1` in the maintainer's repos. No package gets a standing exemption.

## Further Notes

Where the code departs from the decisions above:

- With a `uv.toml` beside `pyproject.toml`, uv's line goes to the top level of `uv.toml`, and a one-off entry belongs there too. With a `.cargo/config`, cargo's line goes there instead of `.cargo/config.toml`. Each tool ignores the other file.
- `mise lock --check` is skipped when mise's `lockfile` setting is `false`, since it always fails there.
- bake runs mise without `mise trust` on a config whose only setting is the delay and whose tools are plain versions.
