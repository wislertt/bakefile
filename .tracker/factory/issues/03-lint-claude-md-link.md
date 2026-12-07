# 03: `bake lint` checks the `CLAUDE.md` link

Status: ready-for-agent
Blocked by: 02

Spec: [../spec.md](../spec.md), user story 21 and "`AGENTS.md` shape".

## What to build

A fast lint check owned by `BaseFactory`: `bake lint` fails when `.claude/CLAUDE.md` is missing, is a regular file, or is a link to anything other than `../AGENTS.md`, and the message names `bake mc sync --force` as the fix. Today only `mc sync` looks at the link.

## Acceptance criteria

- [ ] Main seam: one test per broken state (missing, regular file, wrong target) and one passing.
- [ ] Live: on a scratch Factory repo, delete the link, `bake lint` fails naming the check; replace it with a regular file, fails; `bake mc sync --force`, lint passes. Output in Comments.
- [ ] Perf: `bake lint` wall time, trunk first; fail on more than 0.2 s added. Numbers in Comments.
- [ ] Factories docs page mentions the check.

## Comments
