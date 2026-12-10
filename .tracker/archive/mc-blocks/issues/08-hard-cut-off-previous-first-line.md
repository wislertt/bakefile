# 08: Hard cut off for the previous first line

Status: resolved

**What to build:** The engine no longer reads a Managed file that starts with the previous first line. The compatibility code and its tests are removed, so the engine knows one first line only.

**Blocked by:** None (can start immediately)

**Status:** resolved

- [x] No code refers to the previous first line
- [x] A file that starts with the previous first line is treated like any file without bake's first line
- [x] A test shows that behaviour through a sync on a temp project
- [x] The managed-content page no longer says the previous first line is accepted

## Comments

- The only mentions left are the literal in the new test (`TestPreviousFirstLine`) and ADR 0006, which ticket 09 updates.
- For ticket 09's upgrade note: a file under the previous first line that is unchanged since `bake.lock` was written still syncs cleanly, because the lock hash matches and the engine never reads the file. A file edited since then (or with no lock entry) is refused like any file without bake's first line: `managed header missing on a file bake.lock manages` or `exists without the managed header`, exit 2, nothing written.
