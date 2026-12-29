# Update a repo

`bake update` brings a repo up to date: tool and dependency upgrades, pre-commit autoupdate, migrations, a managed-content refresh and action pins. Plain `update` runs the tools and project tiers, `-s` adds the platform tier (brew, macOS only for now), and `-f` runs the project tier alone.

## Sub-features

- `update-example` updates bakefile's own `examples/python-package` copy.
- `update-downstream` updates a set-up clone of a real downstream.
- `update-tiers` checks which tiers plain `update`, `-s` and `-f` run.
- `update-release-age` shows `bake update` adding the lines of `release_age_days`, and `actions-up` waiting its days.

## How to get to it (user POV)

- `bake update`, `bake update -s`, `bake update -f`. `--plan` lists the steps by tier.

## Driving it with the sandbox shell

Preconditions:

- `setup-dev` passed in `$RUN/leetcode-py` and its result is staged (`git add -A`).

- **Update.** Run `bake update -v > "$RUN/evidence/update.log" 2>&1; echo "exit=$?" >> "$RUN/evidence/update.log"`. Exit code `0`, the summary reads `✓ update  11 passed, 3 not run` (counts may move with leetcode-py; a `✓` line with no `failed` passes).
- **What it changed.** Run `git diff --stat > "$RUN/evidence/update-diffstat.txt"`. Expect `uv.lock`, `mise.lock` and the version folders in `.mise/locks/` (their new ones show in `git status --short`); `bake.lock` and action pins in `.github/workflows/` change only when a template or an action has a newer version; `uv.lock` keeps `bakefile` at `0.0.0+checkout` from the wheel path.
- **Baseline.** Then `git add -A`.
- **Tiers.** `bake update --plan` selects the project and tools tiers, `-s --plan` the platform tier too and `-f --plan` the project tier alone. Run `bake update -f -v --exclude actions-up`: the log has no `mise-upgrade`, `uv-python-upgrade`, `uv-tool-upgrade` or brew row, and the summary reads `✓ update  7 passed, 6 not run` (an excluded step is not counted).
- **Release age.** Run `bake --dry-run post-update --no-tiers --include actions-up`: it prints `actions-up --yes --min-age 1`. Add `release_age_days = None` to the class in the clone's `bakefile.py` and run it again: `--min-age 3`. Then `git restore bakefile.py`, delete the `exclude-newer` line from `pyproject.toml` and run `bake post-update --no-tiers --include release-age`: it prints `Added [tool.uv] exclude-newer = '1 day' to pyproject.toml`. Then `git restore pyproject.toml uv.lock`.

## Gotchas

- Plain `update` leaves out the platform tier. On Linux, `bake update -s` runs that tier as a dry run: it warns that `linux` is not officially supported and prints the three `brew` commands. On macOS `-s` changes the whole machine: check it with `--plan` and report the real brew steps as not run.
- `bake --dry-run update` ends with the `bake post-update` command, without its steps, so preview `actions-up` through `post-update`.
- A repo whose locked `bakefile` is younger than the delay, or whose lock holds a package without a publish time, gets a warning instead of the uv line. The wheel this run installs has no upload time, so it does not show here: `tests/unit/bakelib/spaces/base/test_release_age.py` covers it.
- That a package updated early stays through the next update needs a release younger than the delay: `tests/integration/fixtures/bakelib/test_release_age.py` covers uv and mise with its own package index.
- `actions-up` calls GitHub's API, anonymously unless the caller set `GITHUB_TOKEN`. A failure on its rate limit is an environment limit, handled as Launch in `SKILL.md` says. Without a token, a second update within the hour failed on it (2026-12-24), so run the full `update` first and later ones with `--exclude actions-up`.
- `uv-upgrade` relocks every package; a `bakefile` back on a PyPI version in `uv.lock` means the update dropped the wheel, and the rest of the run no longer tests this build: rerun the Doctor.
- `exec: node: not found` from `actions-up` or `oxfmt` is a known bakefile defect: record it as failed, naming the node-for-npm-tools fix, not as pass or environment limit.
