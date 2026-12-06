# 03: The launcher loads `logging` only with `-v`

Status: ready-for-agent
Blocked by: None (can start immediately)

Spec: [../spec.md](../spec.md), "Launcher without `logging`".

## What to build

The launcher imports `logging` only when the verbosity asks for log output. Without `-v` its first process loads no logging module; `bake -v` debug output stays the same. The launcher stays stdlib-only (ADR 0018).

## Acceptance criteria

- [ ] Blocklist entry in this commit: the launcher's first process loads no `logging` module without `-v`.
- [ ] `bake -v <command>` debug output unchanged (existing launcher output tests pass).
- [ ] The launcher allowlist test still passes.
- [ ] Paired first-process timing before and after recorded in the comments (review measured about 5ms).

## Comments
