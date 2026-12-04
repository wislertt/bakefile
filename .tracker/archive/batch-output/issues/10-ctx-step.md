# 10: `ctx.step` marks a step like a sequential entry

Status: ready-for-human

Blocked by: 09

Spec: [dogfood MetaBakebook, a modern batch display, and the console in the same look](../spec.md); new, add its stories to the spec when built. Look chosen on 2026-12-01 from `tmp_step_demo.py` (scenes `pass-dim`, `fail-dim`, `nested-dim`, `collapse`, `collapse-fail`, `nested-collapse`, `gha`).

**What to build:** a `with console.step(name, collapse=False):` context manager, also reachable as `ctx.step`, that opens a step like a batch entry and always closes it with a result line. It replaces `console.start` and `console.end`, which are removed: of about 73 `console.start` calls (23 in bakelib, about 50 in other repos) almost none is closed, and `console.end` is used once.

```
● Setting up tools
❯ mise install
mise all tools are installed
✓ mise install  0.5s                       ← ctx.run inside a step: command name dimmed
✓ Setting up tools  1.8s                   ← step end: bold name
                                           ← blank line after each step
● Setting up project
❯ uv sync
error: no solution found
✗ uv sync  exit 1  0.4s
✗ Setting up project  exit 1  0.9s         ← the exception re-raises
```

- [x] `console.step(name, *, collapse=False)` in `bake.ui`, the current step held in a `contextvar` so `run()` sees it without a `ctx`; `ctx.step` is the same function: `● name` (`start_line(name, None)`) on enter; on exit `result_line(name, code, seconds)` then a blank line; an exception gives `✗ name  exit N`, with N from `typer.Exit`, `CalledProcessError` or 1, and re-raises
- [x] Inside a step, the name in a `ctx.run` result line is dimmed (not bold); the `✓`/`✗` mark, `exit N` and the time keep their styles; outside a step `ctx.run` is unchanged
- [x] Nested steps print flat, no indent
- [x] `collapse=True` on an interactive terminal: one spinner line for the step with the 8-line window over every `ctx.run` inside it, then only the step's result line on a pass. On a failure: the `✗` line, then under the `│` gutter one result line per passed command (cut to fit, keeping the `exit N  time` tail) and the full output of the failing command (`❯ cmd`, its output, its `✗` line). The commands inside run through the `run(collapse=True)` reader path, not a pty
- [x] Without an interactive terminal, `collapse=True` prints as `collapse=False`
- [x] A collapsing step inside a collapsing step folds into the outer window
- [x] GitHub Actions: the outermost step prints `::group::name` instead of its `●` line, and its result line after `::endgroup::`, so it shows when folded; nested steps print `●`/`✓` inside the group
- [x] `dry_run`: the step prints `●` and its result line as usual; the commands inside print `❯ cmd` only
- [x] `console.start`, `console.end` and their `open`/`close` marks removed (breaking, noted in the changelog); a heading over a list becomes `console.info`
- [x] bakelib Spaces move from `console.start` to `ctx.step` where a heading opens a step: `setup-dev`, `update`, `post-update`, `assert-setup-dev`, migrations, dvc, fnox, lib `publish`; a `console.success` that only closes the step is dropped
- [x] Unit tests at the run seam: pass, failure and re-raise, dimmed names inside a step only, nesting, collapse pass and failure, the non-interactive fallback, the GitHub Actions group, dry run
- [x] `step`, `step-fail`, `step-collapse`, `step-collapse-fail` and `step-nested` scenes in `bake console-demo`; `tmp_step_demo.py` deleted
- [x] Docs: `src/bake/ui/README.md`, `docs/site/concepts/context.mdx`, and the story list in the spec

## Comments

Name `step` chosen on 2026-12-01 over `group`, from [research/step-naming.md](../research/step-naming.md): a CI group only folds output, while a step ends with a result.

Other repos to migrate after release: data-kit (including the `Impersonator`, which opens the step in its `ExitStack`), content-factory, dotfiles, gcp-landing-zone.
