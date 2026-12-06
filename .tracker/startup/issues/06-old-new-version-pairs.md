# 06: Old/new version pairs

Status: ready-for-agent
Blocked by: 04

Spec: [../spec.md](../spec.md), "Compatibility contracts" and Testing Decisions seam 1.

## What to build

A script environment can pin a different bakefile than the global `bake`, so re-invocation must work in both directions. Cells on the ticket 04 setup, Ubuntu only:

- New first process, old re-invoked process: the checkout as the first process, the last PyPI release installed in the script environment.
- Old first process, new re-invoked process: the last PyPI release as the first process, the checkout installed in the script environment.

The "last release" is one constant, starting at 0.0.95, bumped by the release flow (or read from the latest tag at test time if that is simpler and stable).

## Acceptance criteria

- [ ] Both directions run a command successfully with the right target Python and exit code.
- [ ] Pre-run output appears exactly once in both directions.
- [ ] The release constant has one home and the release flow (or a documented step) keeps it current.
- [ ] Cells use the isolated uv cache, with the PyPI download cached across cells in one run.
