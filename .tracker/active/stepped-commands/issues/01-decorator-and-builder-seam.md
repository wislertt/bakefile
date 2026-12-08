# Decorator and builder seam

Type: prototype
Status: open

## Question

Does `@stepped_command`, with the steps built in a separate overridable `_get_<name>_steps(...)`, read well for the author of a command and for a child that changes it?

Build it on `prototype/stepped-commands` and answer:

- The name: `@stepped_command`, or `@command(stepped=True)`.
- How the wrapper adds the ten shared options to the method's own parameters so `--help` matches today's, and how per-command defaults (`fail_fast=`) are given.
- How the method's own parameters (`--version`, `--target`) reach the builder.
- The decorated method stays callable from Python with the shared options, since a command calls another today (`self.lint(exclude=[...])`).
- What happens when a child overrides the decorated method instead of the builder: an error at bakebook load naming the seam, or something else.
- Whether a command with no tiers and no checkpoints stays as short as names and functions.

The proposal and its reasoning are under "The decorator" in [notes.md](../notes.md).
