# 08: Hard cut off for the previous first line

**What to build:** The engine no longer reads a Managed file that starts with the previous first line. The compatibility code and its tests are removed, so the engine knows one first line only.

**Blocked by:** None (can start immediately)

**Status:** ready-for-agent

- [ ] No code refers to the previous first line
- [ ] A file that starts with the previous first line is treated like any file without bake's first line
- [ ] A test shows that behaviour through a sync on a temp project
- [ ] The managed-content page no longer says the previous first line is accepted
