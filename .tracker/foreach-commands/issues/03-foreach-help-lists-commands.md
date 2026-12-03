# 03: `bake foreach --help` lists foreach commands

Spec: [foreach commands](../spec.md).

**What to build:** `bake foreach --help` tells a user what they can run. The usage line shows the declared command names, and an epilog lists each foreach command with its default arguments, its concurrency when set and its SubBakebooks, then the resolved SubBakebook paths, and states that typed arguments replace the default arguments whole.

**Blocked by:** 02

**Status:** ready-for-agent

- [ ] The usage line shows the declared command names.
- [ ] The epilog lists each command's default arguments, concurrency (when set) and SubBakebooks, and the resolved SubBakebook paths.
- [ ] An empty table shows "none declared".
- [ ] The help states that typed arguments replace the default arguments.
- [ ] A SubBakebook entry matching no bakefile does not fail the help; it is shown as matching nothing.
- [ ] The MetaBakebook docs show the help.
