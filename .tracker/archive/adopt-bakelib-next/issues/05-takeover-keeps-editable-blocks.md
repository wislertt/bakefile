# 05: Takeover keeps editable blocks

**What to build:** A project bringing a hand-written file under management keeps its block contents (pins, settings) when the file matches the template outside the editable blocks, without `--force` (spec: Takeover, user stories 58, 59; glossary: Takeover).

**Blocked by:** None (can start immediately)

**Status:** resolved

- [x] A headerless file with no lock entry that matches the template outside its editable blocks is taken over, with each block's content read from the file and recorded in `bake.lock` where it differs from the default
- [x] Such a takeover needs no `--force` and is reported with a note
- [x] A headerless file that differs outside the blocks still errors without `--force`, and with `--force` gets the defaults (git diff shows what was dropped)
- [x] A file equal to the defaults is taken over as today
- [x] ADR 0009 records the narrowed rule
- [x] Sync tests on a temp project cover all four cases

## Comments

- 2026-12-01: The `(editable)` marker lines and bakefile values count as fixed text: a hand file without the markers, or with a bakefile value that differs, is not taken over. A file copied from a rendered one with the header removed is. Also updated ADR 0006's pointer to 0009 and the "Files without the header" section of the managed-content docs page.
