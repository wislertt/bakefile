# 09: Launcher for `bakefile` and `bf`

Status: ready-for-agent
Blocked by: 08

Spec: [../spec.md](../spec.md), phase 4, "Launcher".

## What to build

`bakefile` and `bf` point at the launcher too. `bakefile env` and `bakefile export`, the commands that need the target Python, re-invoke through it with `-m bake.cli.bakefile` and print `Using: <path>` once, from the launcher. Every other `bakefile` command (`init`, `lint`, `which`, `uv`, `venv`, `add-inline`, `find-python`, and anything without a known command name) hands over to bake in-process; the fallback rules from ticket 08 apply to `bakefile`'s own options.

## Acceptance criteria

- [ ] `bf` and `bakefile` behave identically (end-to-end cells for both).
- [ ] `Using:` appears exactly once for `env` and `export`, with and without re-invocation.
- [ ] Commands that do not re-invoke behave as before; the end-to-end matrix passes unchanged.
- [ ] Parity cases cover `bakefile`'s options.
- [ ] Launcher allowlist holds for `bakefile env` with re-invocation.
