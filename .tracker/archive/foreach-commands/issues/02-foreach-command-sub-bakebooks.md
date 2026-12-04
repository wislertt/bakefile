# 02: A foreach command's own SubBakebooks

Spec: [foreach commands](../spec.md).

**What to build:** A foreach command can say which SubBakebooks it exists in (paths or globs, default all), so `bake foreach foo` runs only where `foo` exists instead of failing in the rest. An entry outside the MetaBakebook's own SubBakebooks fails at load. `--include` and `--exclude` narrow within the command's set.

**Blocked by:** 01

**Status:** resolved

- [x] `ForeachCommand` takes `sub_bakebooks`; a command limited to some SubBakebooks gets tasks only for those.
- [x] An entry that matches no SubBakebook of the MetaBakebook fails at load with a message naming the entry.
- [x] `--include`/`--exclude` apply after the command's set; a filter matching nothing in that set fails as today.
- [x] The root bakefile declares `foo` only in `examples/simple`.
- [x] The MetaBakebook docs describe the field and the selection order.

## Comments

- An entry inside a glob that matches no SubBakebook (e.g. `examples/nope` against `examples/*`) passes the load check, which compares patterns only, and fails when the command runs, naming the entry (commit `ced6285`). This is deliberate: the load check reads no files, and the run time check catches what it lets through.
