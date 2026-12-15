# 02: Clashing declarations and block entries fail sync

Status: ready-for-agent

**Blocked by:** 01

**What to build:** When two Spaces declare one label (case-insensitively) or one repository setting with different values, `bake mc sync` fails with a `ManagedContentError` naming both Space classes and both values and saying to drop one in the declaring method, worded like the zerv flow job-name errors. When a repo writes a declared label name or setting key again in the `labels` or `repository` block, sync fails naming it and saying to drop the declared one in the bakebook to keep the written one. See the spec's "Conflicts and dedupe".

- [ ] The declarer of each entry is found by walking the bakebook's MRO: a class that overrides a declaring method owns what its call returns minus what the next overriding class's call returns.
- [ ] Two Spaces declaring one label with a different colour or description fail sync naming both Spaces and both values; a case-only name difference counts as one label.
- [ ] Two Spaces declaring one setting key with different values fail the same way; keys compare exactly.
- [ ] A label (case-insensitively) or setting key in the `labels` or `repository` block that is also declared fails sync, through `content.checks` as `_check_block_jobs` does; the `repo` block is not parsed.
- [ ] Seam 1 tests drive sync and assert the error messages, including the case-only block clash; no test reads the MRO walk directly.
- [ ] Docs: item 5 of the "GitHub settings" part describes both errors.
