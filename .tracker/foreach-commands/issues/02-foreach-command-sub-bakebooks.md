# 02: A foreach command's own SubBakebooks

Spec: [foreach commands](../spec.md).

**What to build:** A foreach command can say which SubBakebooks it exists in (paths or globs, default all), so `bake foreach foo` runs only where `foo` exists instead of failing in the rest. An entry outside the MetaBakebook's own SubBakebooks fails at load. `--include` and `--exclude` narrow within the command's set.

**Blocked by:** 01

**Status:** ready-for-agent

- [ ] `ForeachCommand` takes `sub_bakebooks`; a command limited to some SubBakebooks gets tasks only for those.
- [ ] An entry that matches no SubBakebook of the MetaBakebook fails at load with a message naming the entry.
- [ ] `--include`/`--exclude` apply after the command's set; a filter matching nothing in that set fails as today.
- [ ] The root bakefile declares `foo` only in `examples/simple`.
- [ ] The MetaBakebook docs describe the field and the selection order.
