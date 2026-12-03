# 06: Dry run reaches the SubBakebooks

Spec: [foreach commands](../spec.md).

**What to build:** Under `bake -n foreach update`, each SubBakebook runs its own dry run, so the user sees what each would do instead of only the command lines foreach would start.

**Blocked by:** None (can start immediately)

**Status:** ready-for-agent

- [ ] Under a dry run, each child command line carries the dry-run flag and the child process is started.
- [ ] Without a dry run, no child command line carries it.
- [ ] The MetaBakebook docs describe the dry run.
