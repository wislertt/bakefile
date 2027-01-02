# Lint

`bake lint` runs the Space's lint steps: migration and managed-content checks, a Factory's checks (`steering`, `doc-links`, `tracker-layout`, `claude-md-link` and `design-principles`), formatters, linters, type checks and the downstream's own steps.

## Sub-features

- `lint-example` lints bakefile's own `examples/python-package` copy.
- `lint-downstream` lints a set-up, updated clone of a real downstream.
- `lint-fix-rerun` fails a run that fixes a file, says to run again, and passes on the next run.
- `lint-pre-commit` runs the repo's pre-commit hooks on all files as a slow step, and fails a run whose hook changes a file.
- `lint-release-age` warns about a config file whose delay is missing, and fails on one that is missing or differs once a bakebook sets `release_age_days`.

## How to get to it (user POV)

- `bake lint`, also run by the repo's pre-commit hook.

## Driving it with the sandbox shell

Preconditions:

- `update` passed in `$RUN/leetcode-py` and its result is staged.

- **Lint.** Run `bake lint > "$RUN/evidence/lint.log" 2>&1; echo "exit=$?" >> "$RUN/evidence/lint.log"`. Exit code `0`, the summary reads `✓ lint  21 passed, 3 not run` (counts may move with leetcode-py; a `✓` line with no `failed` passes); `managed-content-drift` reports `managed content up to date`.
- **No rewrite.** Run `git diff --stat`. Empty: lint leaves the tree as `update` left it.
- **Fix, then rerun.** Add a badly formatted file and make `uv.lock` stale: `printf 'x = {"a":1}\n' > unformatted.py && uv add --frozen iniconfig`. Run `bake lint --no-tiers --include uv-lock --include ruff-format > "$RUN/evidence/lint-fix-1.log" 2>&1; echo "exit=$?" >> "$RUN/evidence/lint-fix-1.log"`. Exit code `1`, the summary reads `✗ lint  0 passed, 2 failed, 22 not run`, and each step prints ``If files changed, run `bake lint` again.`` Both are fixed: `unformatted.py` holds `x = {"a": 1}`, and `git diff --stat` lists `uv.lock`. Run the same command again, into `lint-fix-2.log`. Exit code `0`, the summary reads `✓ lint  2 passed, 22 not run`. Then `git restore pyproject.toml uv.lock && rm unformatted.py`.
- **Hooks.** Add a tracked file with a trailing space: `printf 'x \n' > trailing.txt && git add trailing.txt`. Run `bake lint --no-tiers --include pre-commit > "$RUN/evidence/lint-hooks-1.log" 2>&1; echo "exit=$?" >> "$RUN/evidence/lint-hooks-1.log"`. Exit code `1`, the log holds `❯ SKIP=lint pre-commit run --all-files` and `If files changed, run the same command again.`, and `trailing.txt` has no trailing space. Run the same command again, into `lint-hooks-2.log`. Exit code `0`. Then `git rm -qf trailing.txt`. `.github/workflows/lint.yml` has a `cache-pre-commit` step and no `run-pre-commit` step.
- **Release age, missing.** `release_age_days` is 1 by default, and `setup-dev` and `update` added its lines. Delete `minimum_release_age` from `.mise.toml` and `exclude-newer` from `pyproject.toml`, and run `bake lint --no-tiers --include release-age`. Exit code `0`, with `! release-age` and one warning for each of the two files, such as `pyproject.toml: [tool.uv] exclude-newer is missing, but release_age_days = 1 needs '1 day'`, that names `bake setup-dev --no-tiers --include release-age`.
- **Release age, different and equal.** Set `minimum_release_age = "3d"` under `[settings]` in `.mise.toml` and `exclude-newer = "1 day"` under `[tool.uv]` in `pyproject.toml`, and run it again. Exit code `0`: the default says nothing about a value the repo has. Add `release_age_days = 1` to the class in the clone's `bakefile.py` and run it again. Exit code `1`: the `.mise.toml` line reads `is '3d', but release_age_days = 1 needs '1d': change one of the two by hand`, and `pyproject.toml` has no line. Then `git restore bakefile.py .mise.toml pyproject.toml`.

## Gotchas

- A step that reads managed files (`expired-migrations`, `pending-migrations`, `managed-content-drift`, `steering`, `release-age`) failing with `update CONTRIBUTING_SETUP in bakefile.py` is drift in leetcode-py: see the gotchas of [setup-dev](./setup-dev.md).
- leetcode-py's lint regenerates its docs pages (`gen-catalog`, `gen-problems`); a change under `docs/site/` there is a drift in leetcode-py, not in bakefile.
- `exec: node: not found` from `actions-up` or `oxfmt` is a known bakefile defect: record it as failed, naming the node-for-npm-tools fix, not as pass or environment limit.
