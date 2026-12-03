# 08: Every demo scene prints the line that reproduces it

Spec: [foreach commands](../spec.md).

**What to build:** Before its output, every demo scene prints a `$ ...` line that reproduces it when copied: `bake demo <scene> <flags>`, or for a scene with no CLI behind it, `bake demo <scene>` and one dim line naming the API call it shows (such as `ctx.run(..., collapse=True)`). A scene that differs only by a flag becomes that flag on the base demo command.

**Blocked by:** 04

**Status:** ready-for-agent

- [ ] Every existing scene prints its `$ ...` line, in its own command and in `bake demo all`.
- [ ] `stepped-plan` and `stepped-meta-plan` go; `bake demo stepped --plan` and `bake demo stepped-meta --plan` replace them.
- [ ] `bake demo stepped -v` and `bake demo stepped-meta -v` work, and `demo all` plays a `-v` scene for each.
- [ ] Scenes with different steps (`stepped-fail`, `stepped-flat` and the like) stay separate commands.
- [ ] `bake demo all` fails when a scene printed no `$ ...` line, and ends with its success line otherwise.
