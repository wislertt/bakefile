# 10: bakelib lazy imports

Status: ready-for-agent
Blocked by: 03

Spec: [../spec.md](../spec.md), phase 5.

## What to build

A `bakefile.py` that uses bakelib stops paying for dependencies no task in the run uses. keyring, pathspec, tenacity and zerv, plus anything else the baseline report (ticket 03) shows above a few ms and not needed at load, move into the functions that use them. Public names stay importable from the same modules; type-only imports move under `TYPE_CHECKING`. A missing optional dependency raises the same error as today, at the point of use.

## Acceptance criteria

- [ ] Import-budget blocklist (fast test, from the trace): `bake --help` with a `bakefile.py` that uses bakelib's common Spaces loads none of the moved modules; entries added in this commit.
- [ ] A task that needs a moved dependency still works (existing tests), and a missing optional dependency gives the same error text at use.
- [ ] Every public bakelib name still imports from its current module.
- [ ] `bake bench-startup` gain recorded in the ticket comments.
