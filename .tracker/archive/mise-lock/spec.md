# Lock every repo's mise tools in `mise.lock`

Status: ready-for-agent

Approved for writing by the maintainer on 2026-12-18, after the jactionlint break of 2026-12-17. Auto-grilled on 2026-12-18 (see "Decisions record"). On 2026-12-18 the maintainer settled the two questions it raised: no Migration creates the first lock (`bake update` and `bake setup-dev` do), and `locked_verify_provenance` stays off. Nothing is open. This spec assumes `jactionlint` is pinned to `2.7.2` in bakefile's `.mise.toml` (a separate PR): mise 2026.12.9 cannot resolve jactionlint's version list at all while its new signer is rejected, so no lock can hold it under `latest`.

## Problem Statement

Every bakelib repo lists its mise tools as `latest` with no lock. Which version a machine gets depends on when it last installed: a CI job that restores mise-action's cache keeps an old version, and a fresh install takes whatever was released that day. On 2026-12-17 jactionlint 3.0.0 (renamed arbitre, signed by an identity mise rejects) broke every fresh install. In bakefile, Ubuntu and Windows jobs stayed green on a cached 2.7.2, while the macOS jobs and the deploy jobs (which restore no cache) failed, and two tagged releases, v0.0.126 and v0.0.127, never reached PyPI. Nothing on the maintainer's Mac had changed. Python and Node dependencies are already locked (`uv.lock`, `bun.lock`); mise tools are the gap.

## Solution

Each repo commits a `mise.lock` beside its mise config, plus the dependency folders mise keeps for npm and pipx tools under `.mise/locks/`. The lock is written and moved only on the maintainer's Mac, by commands they already run:

- `bake update` moves it: its `mise-upgrade` step runs `mise upgrade`, and the lock follows the upgraded versions.
- `bake setup-dev` installs the locked versions and no longer upgrades.
- `bake update` and `bake setup-dev` run `mise lock` when a repo has no `mise.lock`, so a repo adopts the lock the next time the maintainer runs either. Until then it behaves as today: mise-action adds `--locked` only when a lock exists.
- CI needs no new step: mise-action already sees `mise.lock`, runs `mise install --locked`, and keys its cache on the lock. A tool missing from the lock, or a lock edited by hand, fails the job instead of installing something else.

A broken upstream release now costs nothing: `mise upgrade` warns that it could not check the tool, keeps the locked version, and every machine and CI job stays on it.

## User Stories

1. As the maintainer, I want CI, deploy jobs and my Mac to run the same mise tool versions, so that a release does not fail on a tool nobody chose to upgrade.
2. As the maintainer, I want a broken upstream release to leave my tools on their locked versions, so that a red `cd` cannot come from outside my repos.
3. As the maintainer, I want tool upgrades to happen only in `bake update`, so that I see them in the diff of one commit and can revert them.
4. As the maintainer, I want `bake update` to work as today, so that adopting the lock changes no habit.
5. As the maintainer, I want `bake setup-dev` to install the locked versions and upgrade nothing, so that a fresh clone gets what CI tested.
6. As the maintainer, I want the first lock written for me in each repo, so that I adopt it by running `bake update` or `bake setup-dev` once per repo.
7. As the maintainer, I want a repo with no lock yet to keep working as today, so that adopting the lock waits for my next update and breaks nothing before it.
8. As the maintainer, I want the lock to hold entries for every platform CI runs on (Linux, macOS, Windows), though I generate it only on my Mac, so that no CI job resolves a version itself.
9. As the maintainer, I want a tool added by a Space (`mise use`) to be locked for every platform at once, so that the next CI run does not fail on a missing entry.
10. As the maintainer, I want CI to fail when `.mise.toml` asks for a tool the lock does not hold, so that a hand edit without a relock is caught on the pull request.
11. As the maintainer, I want the npm and pipx tools' dependency graphs locked too, so that a transitive dependency cannot change under a locked tool.
12. As the maintainer, I want `bake lint` to leave the lock's dependency folders alone, so that a formatter does not break the lock's digests.
13. As the maintainer, I want the deploy jobs, which restore no cache, to install exactly the locked versions, so that a release runs the tools its pull request ran.
14. As the maintainer, I want CI's mise new enough to read the lock my Mac writes, so that a cached old mise does not fail on the lock format.
15. As an agent running `bake update`, I want a tool that could not be checked shown as a warning in the update's output, so that I can report it without the update failing.
16. As the maintainer of a repo with its own mise tools, I want them locked the same way, so that I need no per-repo setup.

## Implementation Decisions

### Where the lock is written and moved

- The base Space's `mise-tools` setup-dev step runs `mise use` for each missing tool, then `mise lock` when no `mise.lock` sits beside the mise config, then `mise install`, `mise doctor` and `mise list --local`, as today, but no longer `mise upgrade`. Setup-dev installs from locks (`uv sync --frozen`, `bakefile sync --frozen`); `bake update` upgrades.
- `mise install` stays without `--locked` locally: when the maintainer edits `.mise.toml` by hand, it adds the missing entries to the lock. Measured: `mise use` adds a new tool's entries for all 7 platforms (linux arm64/x64 and musl, macos arm64/x64, windows-x64).
- The `mise-upgrade` update step runs `mise use` for each missing tool (as `mise-tools` does, so `python` is in place before the first lock; see below), then `mise lock` when no `mise.lock` exists, then plain `mise upgrade`. Measured: `mise upgrade` moves entries locked under `latest`, and the lock follows. `mise install` never moves them.
- The first lock comes from these steps, not a Migration: bakefile principles, "No migration for what `bake update` or `bake setup-dev` can do" (maintainer, 2026-12-18). Measured: `mise lock` writes `mise.lock` (not `.mise.lock`) even beside a `.mise.toml`, and plain `mise install` does not create a lock.
- No lint check for a missing lock: a repo without one runs as today until the maintainer's next `bake update` or `bake setup-dev`.
- The first `mise install` after a lock is written adds `*-baseline` sections and npm provenance blocks (about 28 sections, once). In `bake setup-dev` this lands in the same run as the lock. After `bake update` alone it may land with the next `bake setup-dev`, a harmless second churn commit.
- No `lockfile_platforms` setting: a new lock on the Mac gets all 7 platforms by default, and later relocks keep the platforms already in the file.

### Python for pipx tools

- The base Space's mise tools gain `python`, at `latest` like the others. Measured: `mise lock` writes a `uv.lock` dependency folder for each pipx tool even without python, but a fresh `mise install --locked` then fails ("Python graph installs require an installed interpreter"). Without `--locked` it falls back to version-only installs with a warning. mise-action adds `--locked` whenever a lock exists, so every CI job would fail without python. With python in the tools, a fresh locked install passed in 7.5 s.
- Measured on the Mac: mise does not read `.python-version` (so `build.yml`'s matrix write does not clash with the lock). On the Mac `uv venv` still picks uv's own managed Python over mise's, but only because uv-managed Pythons exist there. On a CI runner PATH order decides: mise's Python sits ahead of the matrix Python (seen on Windows), so a uv project with no `.python-version` builds on mise's Python. The repo's own jobs write `.python-version`; the e2e project-level sandbox projects and release wrappers are built with `UV_PYTHON` set to the test's interpreter, while inline scripts still pick by `requires-python`.

### The dependency folders

- `.mise/locks/<backend>-<tool>/<version>/` is committed with `mise.lock`. Nothing in the gitignore template or `bake clean` touches it.
- bake's `oxfmt` lint step excludes it by adding `'!.mise/locks/**'` to the command it runs. Measured: oxfmt reformats the npm tools' `aube-lock.yaml`, and the next fresh `mise install --locked` fails with "dependency sidecar ...: digest mismatch". The exclusion goes in the command, not the managed `oxfmt.config.ts`, whose `ignorePatterns` sit in the repo's editable block. Measured: the `!` pattern leaves the file untouched.
- `mise.lock` and `uv.lock` are TOML, which oxfmt does not format, and `toml-sort-mise` sorts only the mise config. The pre-commit whitespace and end-of-file hooks find nothing to change in the files mise writes.

### CI templates

- The cache key needs no change: mise-action hashes `mise.lock` (and the other mise lock names) into its own cache key, with no fallback restore key, so a changed lock always installs afresh. bakelib's `cache-deps` key holds the project's dependencies, not mise tools.
- `MISE_LOCKED` is not set: mise-action v5.6.0 adds `--locked` to its `mise install` whenever it finds a lock, and no later CI step installs mise tools.
- The `setup-mise` steps carry no `min_version`. Dropped after ticket 02 first added it: mise-action v5.6.1 keys its cache on a hash of `mise.lock` with no fallback restore key, so a changed lock always gets a fresh mise (the latest release older than 24 hours); lockfile version 5 is readable since mise v2026.12.0; an older mise refuses a newer lock with a clear error (`unsupported lockfile version`), never a silent wrong result; and the maintainer does not want the line in the default templates (2026-12-18).
- The docs rows for `mise-tools` and `mise-upgrade` in the Spaces page say what each now does, and the page gains a short note: commit `mise.lock` and `.mise/locks/`, and run `bake update` to move them.
- The deploy jobs keep `cache: false`: their fresh install now reads the lock, which is what they lacked on 2026-12-17.

### When an upstream release breaks `mise upgrade`

- Nothing is added. Measured with the real jactionlint 3.0.0 under a lock entry for 2.7.2 at `latest`: `mise upgrade` prints "Could not check 1 tool for updates", exits 0 and leaves the lock and the installed version unchanged. The warning shows in `bake update`'s output for the agent to report. A broken release can no longer reach a machine.
- A release that installs on the Mac but whose artifact for another platform is broken fails PR CI on that platform, before it reaches `main`.

## Testing Decisions

- Test behaviour through the existing seams: the setup-dev and update steps' commands, the lint step's command line, and the managed-content snapshots. No new seam.
- `mise-tools`: the commands it runs no longer include `mise upgrade`, and include `mise lock` only when a mise config has no `mise.lock` beside it; prior art in `test_base_space.py`.
- `mise-upgrade`: adds missing tools, runs `mise lock` only when the lock is missing, then `mise upgrade`. With no mise config and no tool missing (so no `mise use` writes one), no `mise lock`. With no mise config and a tool missing, `mise use` writes `mise.toml` in the current folder, so `mise lock` then runs and makes a valid lock (checked 2026-12-18 with mise 2026.12.11: `mise use jq@latest` in a git repo with no mise config). Prior art in `test_update_stepped.py`.
- `python` is among the base Space's mise tools, and a repo that already lists it gains no `mise use`.
- The `oxfmt` step's command carries the exclusion; prior art in `test_lint_phases.py`.
- By hand before release: bakefile's own `bake update` writes the lock, and a PR's CI passes on all three operating systems with `mise install --locked` in its logs.

## Out of Scope

- Unpinning jactionlint back to `latest`: that waits for mise to accept the new signer, or for a move to arbitre.
- A lint step that runs `mise lock --check`: CI's locked install already fails on a missing or mismatched entry.
- Failing `bake update` when `mise upgrade` could not check a tool.
- Locking the global mise config (`~/.config/mise`).
- The release-age delay for mise (`minimum_release_age`): the `release-age-delay` spec covers it, and the two work together.

## Further Notes

- Experiments on 2026-12-18 with mise 2026.12.9 on macOS arm64 and in Docker Linux amd64 and arm64, plus mise-action v5.6.0's source (`138657d`), read on 2026-12-18. Each "Measured" above comes from them.
- About 7 lock sections change per tool per update, so `bake update` diffs grow.
- A lock written by a Mac mise less than 24 hours old with a new lock format fails CI with `unsupported lockfile version` until mise-action's 24-hour release age lets it install that mise. Lock format changes are rare (format 4 in 2026.11.1; format 6 only for locked skills).
- Checked on 2026-12-18 with mise 2026.12.11: `mise upgrade` removes the old version's dependency folder. A scratch `npm:mint` locked at 4.3.166, then upgraded under `latest`, kept only `.mise/locks/npm-mint/4.3.187/`; bakefile's own `bake update` (`npm:mint` 4.3.166 to 4.3.187) left one folder per tool. Nothing to act on.

## Maintainer's answers (2026-12-18)

- **No Migration.** A Migration (`LockMiseTools`) that created the first lock was proposed and rejected: `bake update` and `bake setup-dev` run `mise lock` when the lock is missing. Filed as a bakefile principle, "No migration for what `bake update` or `bake setup-dev` can do".
- **Provenance in CI.** mise's `locked_verify_provenance` stays off (mise's default): the lock pins checksums, and the Mac verified provenance when it locked.

## Decisions record

Self-decided on 2026-12-18 by the auto-grill, with sources. The maintainer may change any of them.

1. Lock on for every repo, not opt-in: the brief's objective ("every repo built on bakelib"), and `uv.lock` is always on.
2. setup-dev drops `mise upgrade`: follows setup-dev's frozen installs (`uv sync --frozen`, `bakefile sync --frozen`).
3. Local `mise install` without `--locked`: lets mise add entries on the Mac (let the wrapped tool do its work, design principles 2026-12-17).
4. `mise-upgrade` also adds missing tools: without `python` a lock made by `bake update` alone would fail every CI job's locked install on pipx tools (measured); follows `mise-tools`.
5. `python` added to the base Space's mise tools: required by mise-action's automatic `--locked` (measured); `bun` and `uv` set the pattern of base tools.
6. oxfmt exclusion in bake's command, not the managed config: the config's `ignorePatterns` are the repo's editable block.
7. No cache-key change and no `MISE_LOCKED`: mise-action already does both (read from its source).
8. No `min_version` in the `setup-mise` steps: the lock-keyed cache already installs a fresh mise for a changed lock, an old mise fails loudly, and the maintainer does not want the line in the default templates (2026-12-18).
9. Nothing added for a broken `mise upgrade`: measured harmless under the lock; bakefile principles (scale, no gold-plating).
10. Python for pipx dependencies is locked rather than left version-only: comes with item 5 at no extra cost.
11. No `lockfile_platforms` setting: mise's default set covers every CI platform (measured).
