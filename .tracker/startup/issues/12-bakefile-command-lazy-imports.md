# 12: Lazy imports for each `bakefile` command

Status: ready-for-agent
Blocked by: 03, 09, 11

Spec: [../spec.md](../spec.md), phase 6.

## What to build

Each `bakefile` command imports only what it uses, and the `bakefile` app registers its commands without importing every command's dependencies. Targets come from the baseline report, starting with `bakefile which` and `bakefile --help` not loading pydantic_settings, if the baseline shows that is achievable. Help text, options and output stay the same.

## Acceptance criteria

- [ ] One import-budget blocklist test per `bakefile` command (fast tests, from the trace), each listing the heavy modules that command must not load.
- [ ] `bakefile --help` and each command's `--help` print the same text as before.
- [ ] The end-to-end matrix passes unchanged.
- [ ] `bake bench-startup` gain per command recorded in the ticket comments.
