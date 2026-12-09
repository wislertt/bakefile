# 04: Engine error suggests a fix for touching captures

Status: resolved

**What to build:** A Template author who writes two captures with only blank text between them gets an error that also says what to do: combine the two into one Editable block, or add a fixed line between them. The rule itself does not change, and the engine still allows an author to write their own comment above a block.

**Blocked by:** None (can start immediately)

**Status:** resolved

- [x] The error for whitespace-only text between two captures names both captures and gives both fixes
- [x] Every case of the existing parametrised test of this rule checks the new wording
- [x] The rules for templates in the managed-content page say the same

## Comments

- The "combine the two into one editable block" fix is given only when both captures are editable blocks. When one of the two is a bakefile value, combining is not possible, so the message gives the fixed line fix alone. The cases of the bakefile value parametrised test check that wording.
- The suggestion is also given when nothing at all sits between the two captures (the `adjacent` cases), not only for blank text.
