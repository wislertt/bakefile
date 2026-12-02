# 07: setup-dev and update as stepped commands

Type: grilling

Status: open

## Question

How do setup-dev and update become priority-ordered step dicts, given three things a flat list of zero-argument steps does not cover (found in ticket 02's survey)?

- **The process boundary in update:** after the upgrades, `update` re-runs bake as `post-update` so the new code is imported, and the "after upgrade" steps run there. One dict or two stepped commands?
- **The platform context:** platform steps run inside `_platform_tools_context()` and take `platform` as an argument. Is the platform tier one step, or does each platform step enter the context itself?
- **Step size:** some steps pass a value to the next (dotfiles computes the machine name, then syncs the signing key with it). What is the rule for when several commands are one step?

Also name the priority ladders for setup-dev and update, and say how a step that depends on a child's own CLI flag (leetcode-py's `lint --skip-docs`) is written.
