# 08: Every demo scene prints the line that reproduces it

Spec: [foreach commands](../spec.md).

**What to build:** Before its output, every demo scene prints a `$ ...` line that reproduces it when copied: `bake demo <scene> <flags>`, or for a scene with no CLI behind it, `bake demo <scene>` and one dim line naming the API call it shows (such as `ctx.run(..., collapse=True)`). A scene that differs only by a flag becomes that flag on the base demo command.

**Blocked by:** 04

**Status:** resolved

- [x] Every existing scene prints its `$ ...` line, in its own command and in `bake demo all`.
- [x] `stepped-plan` and `stepped-meta-plan` go; `bake demo stepped --plan` and `bake demo stepped-meta --plan` replace them.
- [x] `bake demo stepped -v` and `bake demo stepped-meta -v` work, and `demo all` plays a `-v` scene for each.
- [x] Scenes with different steps (`stepped-fail`, `stepped-flat` and the like) stay separate commands.
- [x] `bake demo all` fails when a scene printed no `$ ...` line, and ends with its success line otherwise.
