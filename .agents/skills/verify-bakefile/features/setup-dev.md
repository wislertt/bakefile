# Set up a repo

`bake setup-dev` makes a fresh clone ready to work in: it applies pending migrations, writes managed files, installs the mise tools and uv Python, installs dependencies and the pre-commit hooks.

## Sub-features

- `setup-example` sets up bakefile's own `examples/python-package` from a copy.
- `setup-downstream` sets up a fresh clone of a real downstream (leetcode-py).

## How to get to it (user POV)

- `bake setup-dev` in a freshly cloned repo. `--plan` lists the steps by tier.

## Driving it with the sandbox shell

Preconditions:

- The Doctor passes in `$RUN/leetcode-py`, and nothing else ran there yet (the Doctor's `bake --version` builds `.venv`; that is expected).

- **Plan.** Run `bake setup-dev --plan`. The platform tier holds the brew steps; the tools tier holds `mise-tools` and `uv-python-upgrade`.
- **Set up.** Run `bake setup-dev -f -v > "$RUN/evidence/setup-dev.log" 2>&1; echo "exit=$?" >> "$RUN/evidence/setup-dev.log"`. Exit code `0`, the summary reads `✓ setup-dev  7 passed, 4 not run` (counts may move with leetcode-py, and a `✓` line with no `failed` passes); `.venv/`, `mise.lock` and `.git/hooks/pre-commit` exist; mise tools sit under `$RUN/home`.
- **Baseline.** Then `git add -A`, so the next step's `git diff --stat` shows only what it changed.

## Gotchas

- `-f` skips the brew tier on purpose; report it as skipped.
- A migration that needs a person's decision stops with the step reporting `exit 2` (`bake` itself exits `1`) and says what to do (on 2026-12-20, `move-to-arbitre`: rename `.github/jactionlint.yaml` to `.github/arbitre.yaml`). Doing what it says (`git mv`) and rerunning is the user's path, and the stop is the expected behaviour, not a failure. Record it in the evidence.
- Do not `git commit` in the clone: its pre-commit hook runs `bake lint`, which rewrites files and fails the commit. Stage with `git add -A` instead.
