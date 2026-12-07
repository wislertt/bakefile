---
status: accepted
---

# A Factory takes over hand-written steering files

ADR 0009 refuses a headerless file at a managed path unless it already matches the template, `(editable)` marker lines included, and `--force` writes default blocks. That fits config files, but a repo adopting a Factory already has a hand `AGENTS.md` and `docs/agents/` files: none has the marker lines, and `AGENTS.md` is almost all repo text. Under ADR 0009 every adoption would need `--force` and a hand copy of the old text back into the blocks.

So files a Factory manages opt in with `ManagedFile.take_over_hand_file()`, and only those depart from ADR 0009: reading a headerless file, the marker lines are optional (refused when only a marker separates two blocks, since the split would be a guess), and with `into=<block>`, `--force` keeps a file that does not read under the template in that block, cut before the first fixed line bake writes after it and without leading lines that repeat the fixed lines above it. `BaseFactory` uses `into` for `AGENTS.md` (`body`), `CODING_STANDARDS.md` (`body`) and `GLOSSARY-MAP.md` (`repo`). Every other Space keeps ADR 0009 as written.

## Considered Options

- **The same rules for every Space** (the first build). Rejected: it reopens ADR 0009 for config files, where a block-wide takeover repeats the managed text beside it, the problem ADR 0009 removed adoption for.
