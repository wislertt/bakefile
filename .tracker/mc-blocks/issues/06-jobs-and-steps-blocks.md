# 06: Jobs and steps blocks without comments

**What to build:** A repo's own jobs go in a block at the top: directly under `jobs:` in each workflow, and directly under each section banner in ci and cd. A job's block for extra steps has fixed text on both sides. None of these blocks has an `(editable)` comment, and the generated zerv section text carries none. Block names stay as they are. Use the layouts recorded in ticket 01.

**Blocked by:** 01, 05 (05 only because both rewrite the same expected files)

**Status:** ready-for-agent

- [ ] Every jobs block sits at the top of `jobs:` or of its section, with no comment
- [ ] A shown zerv section with no declared jobs still renders and reads back
- [ ] A section whose last declared job ends on a pinned `uses:` renders and reads back
- [ ] Every steps block renders with no comment and no layout that oxfmt rewrites
- [ ] Edits in a jobs or steps block survive a sync
- [ ] The `jobs` Template hook of the security workflow still inserts a company Space's jobs
- [ ] Every workflow case passes the template suite, oxfmt and jactionlint, with its `.expected` file regenerated
- [ ] The managed-content page shows the new section layout and drops the "more jobs below" and "more steps below" lines
