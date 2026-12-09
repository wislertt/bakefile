# 04: Engine error suggests a fix for touching captures

**What to build:** A Template author who writes two captures with only blank text between them gets an error that also says what to do: combine the two into one Editable block, or add a fixed line between them. The rule itself does not change, and the engine still allows an author to write their own comment above a block.

**Blocked by:** None (can start immediately)

**Status:** ready-for-agent

- [ ] The error for whitespace-only text between two captures names both captures and gives both fixes
- [ ] Every case of the existing parametrised test of this rule checks the new wording
- [ ] The rules for templates in the managed-content page say the same
