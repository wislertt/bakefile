# Manage bakefile.py

The `bakefile` command, with `bf` as a second name for it, manages a `bakefile.py` and its environment: it reports which Python each command uses, reads the bakebook's variables, lints the file and wraps uv for its inline metadata.

## Sub-features

- `bf-env` prints a bakebook variable (`bakefile env <name>`).
- `bf-which` reports the invoked and the re-invoked Python, both from this build.
- `bf-lint` lints the `bakefile.py` with pinned ruff and ty.
- `bf-alias` gives `bf` the same commands as `bakefile`.

## How to get to it (user POV)

- `bakefile <command>` or `bf <command>` beside a `bakefile.py`.

## Driving it with the sandbox shell

Preconditions:

- The Doctor passes in `$RUN/leetcode-py`.

- **Which.** Run `bakefile which`. Exit code `0`; the `Invoked Python` line is under `$RUN/built/` and the `Reinvoked Python` line under `$RUN/leetcode-py/.venv`, both `0.0.0+checkout`.
- **Lint.** Run `bakefile lint -b`. Exit code `0`: ruff format, ruff check and ty pass on `bakefile.py`.
- **Alias.** `test_bf_is_bakefile` covers it on Ubuntu only; on another OS run `bf which`. Same output as `bakefile which`.

## Gotchas

- Bare `bakefile lint` lints the whole project too; in leetcode-py its ty step fails on `scripts/gen_problems.py` importing a sibling script, a leetcode-py layout, not a bakefile failure. Drive `-b`.
- `bakefile which` from outside any `bakefile.py` reports only the invoked Python; run it from the clone.
