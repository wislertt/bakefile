# `mise lock` exits 0 on a lock CI cannot install

Status: needs-triage

Raised on 2026-12-20 in the end-to-end test of the `dora` spec; filed by the 2026-12-22 retro.

Under mise's minimum release age, `mise lock` and `mise upgrade` only warn and exit 0 when a just-published pipx package has no uv graph. `bake update` then commits a lock CI cannot install, as example-zerv-flow saw with a beta pin.

Proposal: `mise lock --check` exits 1 on such a lock, so run it in lint, or after `mise upgrade` in `src/bakelib/utils/_mise.py`.
