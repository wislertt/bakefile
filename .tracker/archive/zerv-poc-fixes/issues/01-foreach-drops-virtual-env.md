# `bake foreach` drops VIRTUAL_ENV from the child env

Type: task
Status: resolved

## What to build

`spawn_env()` in `src/bake/ui/run/batch.py` sets `VIRTUAL_ENV=""` to stop a parent PEP 723 env leaking into the child bake. maturin reads the empty string and looks for `bin/python` relative to cwd. Remove the key from the child env instead; the child bake resolves its own env.

## Acceptance criteria

- [ ] The env `spawn_env()` returns has no `VIRTUAL_ENV` key, even when the parent has one set
- [ ] The child still does not inherit the parent's `VIRTUAL_ENV`
- [ ] A regression test covers it
