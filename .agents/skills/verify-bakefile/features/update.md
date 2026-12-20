# Update a repo

`bake update` brings a repo up to date: tool and dependency upgrades, pre-commit autoupdate, migrations, a managed-content refresh and action pins. `-f` leaves out the platform tier (brew), `-ff` the tools tier too.

## Sub-features

- `update-example` updates bakefile's own `examples/python-package` copy.
- `update-downstream` updates a set-up clone of a real downstream.

## How to get to it (user POV)

- `bake update`, `bake update -f`, `bake update -ff`. `--plan` lists the steps by tier.

## Driving it with the sandbox shell

Preconditions:

- `setup-dev` passed in `$RUN/leetcode-py` and its result is staged (`git add -A`).

- **Update.** Run `bake update -f -v > "$RUN/evidence/update.log" 2>&1; echo "exit=$?" >> "$RUN/evidence/update.log"`. Exit code `0`, the summary reads `✓ update  10 passed, 3 not run` (counts may move with leetcode-py; a `✓` line with no `failed` passes).
- **What it changed.** Run `git diff --stat > "$RUN/evidence/update-diffstat.txt"`. Expect `uv.lock`, `bake.lock` and action pins in `.github/workflows/`; `uv.lock` keeps `bakefile` at `0.0.0+checkout` from the wheel path.
- **Baseline.** Then `git add -A`.

## Gotchas

- `actions-up` calls GitHub's API, anonymously unless the caller set `GITHUB_TOKEN`. A failure on its rate limit is an environment limit, handled as Launch in `SKILL.md` says.
- `uv-upgrade` relocks every package; a `bakefile` back on a PyPI version in `uv.lock` means the update dropped the wheel, and the rest of the run no longer tests this build: rerun the Doctor.
- `exec: node: not found` from `actions-up` or `oxfmt` is a known bakefile defect: record it as failed, naming the node-for-npm-tools fix, not as pass or environment limit.
