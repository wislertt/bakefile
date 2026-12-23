# Update a repo

`bake update` brings a repo up to date: tool and dependency upgrades, pre-commit autoupdate, migrations, a managed-content refresh and action pins. Plain `update` runs the tools and project tiers, `-s` adds the platform tier (brew, macOS only for now), and `-f` runs the project tier alone.

## Sub-features

- `update-example` updates bakefile's own `examples/python-package` copy.
- `update-downstream` updates a set-up clone of a real downstream.
- `update-release-age` shows `actions-up` waiting the days of `release_age_days`.

## How to get to it (user POV)

- `bake update`, `bake update -s`, `bake update -f`. `--plan` lists the steps by tier.

## Driving it with the sandbox shell

Preconditions:

- `setup-dev` passed in `$RUN/leetcode-py` and its result is staged (`git add -A`).

- **Update.** Run `bake update -v > "$RUN/evidence/update.log" 2>&1; echo "exit=$?" >> "$RUN/evidence/update.log"`. Exit code `0`, the summary reads `✓ update  10 passed, 3 not run` (counts may move with leetcode-py; a `✓` line with no `failed` passes).
- **What it changed.** Run `git diff --stat > "$RUN/evidence/update-diffstat.txt"`. Expect `uv.lock`, `bake.lock` and action pins in `.github/workflows/`; `uv.lock` keeps `bakefile` at `0.0.0+checkout` from the wheel path.
- **Baseline.** Then `git add -A`.
- **Release age.** Run `bake --dry-run post-update --no-tiers --include actions-up`: it prints `actions-up --yes --min-age 3`. Add `release_age_days = 1` to the class in the clone's `bakefile.py` and run it again: `--min-age 1`. Then `git restore bakefile.py`.

## Gotchas

- Plain `update` leaves out the platform tier; report `-s` as not driven.
- `bake --dry-run update` prints the `bake post-update` command without its steps, so preview `actions-up` through `post-update`.
- That a package updated early stays through the next update needs a release younger than the delay: `tests/integration/fixtures/bakelib/test_release_age.py` covers uv and mise with its own package index.
- `actions-up` calls GitHub's API, anonymously unless the caller set `GITHUB_TOKEN`. A failure on its rate limit is an environment limit, handled as Launch in `SKILL.md` says.
- `uv-upgrade` relocks every package; a `bakefile` back on a PyPI version in `uv.lock` means the update dropped the wheel, and the rest of the run no longer tests this build: rerun the Doctor.
- `exec: node: not found` from `actions-up` or `oxfmt` is a known bakefile defect: record it as failed, naming the node-for-npm-tools fix, not as pass or environment limit.
