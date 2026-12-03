# 01: Foreach commands are an allow-list

Spec: [foreach commands](../spec.md). Glossary: **Foreach command**.

**What to build:** `bake foreach` runs only the commands a MetaBakebook declares in its `foreach_commands` table. Any other command exits 1 before any SubBakebook process starts, with an error that lists the declared foreach commands. A subclass calling `_foreach` directly gets the same rule. This repo declares its own foreach commands, and its examples update step takes `-ff` from the table instead of writing it by hand.

**Blocked by:** None (can start immediately)

**Status:** ready-for-agent

- [ ] `bake foreach <undeclared>` exits 1, starts no runner, and lists the declared commands; an empty table says none are declared.
- [ ] `_foreach` called from another command rejects an undeclared command the same way.
- [ ] The root bakefile declares `update` (default `-ff`), `hello` and `foo`; the update step that updates the examples runs `update` with no fail fast and gets `-ff` from the table.
- [ ] Existing MetaBakebook unit tests that run an undeclared command declare it.
- [ ] The MetaBakebook docs describe foreach commands as the only commands foreach runs; the step-model release notes list the allow-list as a breaking change.
- [ ] `bake demo all` still ends with its success line.
