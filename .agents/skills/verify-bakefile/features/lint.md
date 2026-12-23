# Lint

`bake lint` runs the Space's lint steps: migration and managed-content checks, a Factory's checks (`steering`, `tracker-layout`, `claude-md-link` and `design-principles`), formatters, linters, type checks and the downstream's own steps.

## Sub-features

- `lint-example` lints bakefile's own `examples/python-package` copy.
- `lint-downstream` lints a set-up, updated clone of a real downstream.
- `lint-release-age` fails on a config file whose delay is missing or differs from `release_age_days`.

## How to get to it (user POV)

- `bake lint`, also run by the repo's pre-commit hook.

## Driving it with the sandbox shell

Preconditions:

- `update -f` passed in `$RUN/leetcode-py` and its result is staged.

- **Lint.** Run `bake lint > "$RUN/evidence/lint.log" 2>&1; echo "exit=$?" >> "$RUN/evidence/lint.log"`. Exit code `0`, the summary reads `✓ lint  15 passed, 2 not run` (counts may move with leetcode-py; a `✓` line with no `failed` passes); `managed-content-drift` reports `managed content up to date`.
- **No rewrite.** Run `git diff --stat`. Empty: lint leaves the tree as `update -f` left it.
- **Release age, missing.** `bake lint --plan` lists no `release-age` step. Add `release_age_days = 1` to the class in the clone's `bakefile.py` and run `bake lint --no-tiers --include release-age`. Exit code `1`, with one line each for `.mise.toml`, `pyproject.toml` and `.github/renovate.json5`, such as `pyproject.toml: [tool.uv] exclude-newer is missing, but release_age_days = 1 needs '1 day'`.
- **Release age, different and equal.** Add `minimum_release_age = "3d"` under `[settings]` in `.mise.toml` and `exclude-newer = "1 day"` under `[tool.uv]` in `pyproject.toml`, and run it again. The `.mise.toml` line reads `is '3d', but release_age_days = 1 needs '1d': change one of the two by hand`, and `pyproject.toml` has no line. Then `git restore bakefile.py .mise.toml pyproject.toml`.

## Gotchas

- `release-age` failing with `update add_contributing_intro in bakefile.py` is drift in leetcode-py: see the gotchas of [setup-dev](./setup-dev.md).
- leetcode-py's lint regenerates its docs pages (`gen-catalog`, `gen-problems`); a change under `docs/site/` there is a drift in leetcode-py, not in bakefile.
- `exec: node: not found` from `actions-up` or `oxfmt` is a known bakefile defect: record it as failed, naming the node-for-npm-tools fix, not as pass or environment limit.
