# Lint

`bake lint` runs the Space's lint steps: migration and managed-content checks, a Factory's checks (`steering`, `tracker-layout`, `claude-md-link` and `design-principles`), formatters, linters, type checks and the downstream's own steps.

## Sub-features

- `lint-example` lints bakefile's own `examples/python-package` copy.
- `lint-downstream` lints a set-up, updated clone of a real downstream.

## How to get to it (user POV)

- `bake lint`, also run by the repo's pre-commit hook.

## Driving it with the sandbox shell

Preconditions:

- `update -f` passed in `$RUN/leetcode-py` and its result is staged.

- **Lint.** Run `bake lint > "$RUN/evidence/lint.log" 2>&1; echo "exit=$?" >> "$RUN/evidence/lint.log"`. Exit code `0`, the summary reads `✓ lint  15 passed, 2 not run` (counts may move with leetcode-py; a `✓` line with no `failed` passes); `managed-content-drift` reports `managed content up to date`.
- **No rewrite.** Run `git diff --stat`. Empty: lint leaves the tree as `update -f` left it.

## Gotchas

- leetcode-py's lint regenerates its docs pages (`gen-catalog`, `gen-problems`); a change under `docs/site/` there is a drift in leetcode-py, not in bakefile.
- `exec: node: not found` from `actions-up` or `oxfmt` is a known bakefile defect: record it as failed, naming the node-for-npm-tools fix, not as pass or environment limit.
