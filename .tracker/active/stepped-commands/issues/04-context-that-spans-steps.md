# A context that spans steps

Type: prototype
Status: open
Blocked by: 03

## Question

How does a stepped command hold something open across several steps and close it afterwards, also on failure?

Real cases: cloud impersonation around nine steps of a deploy, and the version bump that writes a version into `pyproject.toml` or `Cargo.toml` and restores it. Today both are `with` blocks around a method body.

Options seen:

- (a) One context around the whole command. It also wraps steps that do not need it.
- (b) A context per checkpoint, entered when its first selected step starts and exited after its last, and not entered when none of its steps is selected. The developer leans here.
- (c) Each step enters the context itself. No new concept, but an impersonation would be set up and torn down once per step.

Build (b) on `prototype/stepped-commands` and answer:

- Where the context is declared, and how a child adds or replaces one.
- That it composes under a join: each member brings its own.
- The version bump as one: `build` bumps and restores, and `deploy` bumps again only where the upload reads the version file (a crate yes, a wheel upload no). A step that must run before the bump (building the tool that computes the version) sits at an earlier checkpoint.
- What happens to the context when a step fails, on Ctrl-C, under `--include` of one step, on a dry run, and with parallel steps.
- How its own output and failure show: `around=` today prints outside the step's row.
- Its name, for the glossary.
