# 07: Draft the pydantic-settings `asyncio` issue and PR

Status: ready-for-agent
Blocked by: None (can start immediately)

Spec: [../spec.md](../spec.md), "Upstream".

## What to build

Drafts only; nothing is sent upstream. pydantic-settings imports `asyncio` at the top of its main module and uses it only to run `async def` CLI commands. Draft an issue with paired measurements of a plain `import pydantic_settings` before and after, and a minimal PR that moves the import into the branch that runs async commands, with a test that importing the package does not load `asyncio`. The PR branch goes to the maintainer's fork when the maintainer says so. Once an upstream release carries the fix, a follow-up commit raises bake's pydantic-settings floor and adds `asyncio` to the blocklists.

## Acceptance criteria

- [ ] Issue text drafted in the comments, in the maintainer's plain voice, no AI attribution, naming no other issue or PR.
- [ ] Patch drafted and checked against pydantic-settings' own test suite locally; note whether the open PR touching the same async block conflicts.
- [ ] Measured saving (paired runs) in the draft (review measured about 15ms).
- [ ] Nothing pushed, opened or commented anywhere until the maintainer asks.

## Comments
