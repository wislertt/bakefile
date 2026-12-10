# 07: `.gitkeep` in required folders

Status: resolved
Blocked by: None (can start immediately)

Spec: [../spec.md](../spec.md), Checks and folders (stories 59 to 61).

## What to build

bake writes a `.gitkeep` in every folder a Factory repo must have that can start empty, so the folder exists after a clone: `docs/adr/` from `BaseFactory`, and the three tracker folders from the local markdown tracker variant. Each is a Managed file with a header, because bake does not adopt a file with no header (ADR 0009). `docs/agents/domain.md` stops telling agents to create `docs/adr/` on first use.

## Acceptance criteria

- [x] Main seam: after sync on an empty project the four folders exist and each holds a `.gitkeep`; a second sync changes nothing.
- [x] A folder that already has files gains the `.gitkeep` without touching them.
- [x] The tracker check passes on a project that has only the `.gitkeep` files in the tracker folders.
- [x] `docs/agents/domain.md` no longer says to create `docs/adr/` lazily.
- [x] The doc's two "(planned)" notes on empty folders are removed.
