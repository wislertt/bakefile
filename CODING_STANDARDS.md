<!-- managed by bakefile; edit only the parts marked "editable" -->

<!-- (editable) this repo's own standards, down to "Steering files" -->

# CODING_STANDARDS.md

**Coding standards for bakefile, enforced in review**

Mechanical rules live in `ruff` and `ty` (`bake lint`). This file holds the judgement calls.

## Naming

- Name the variable `bakebook` (never `bakebook_app`, `bakebook_cli`), in user `bakefile.py` files, internal code, tests and docs.

## Types

- Put `Field()` inside `Annotated` (`Name = Annotated[str, Field(min_length=1)]`), not on the assignment.

## Docstrings

- Multi-line docstrings use NumPy format.

## Spaces: the seam rule

Every repo- or stack-dependent part of a Space is a named seam a repo reaches without copying. A repo that must copy a method, a template or a private name to change one thing ends up with a staging package. New and changed Spaces are reviewed against this rule.

| What varies                         | Seam                                                                                                                                                                                                   |
| ----------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------ |
| A step of a command                 | A named step: a step in `_get_lint_steps()`, `_get_setup_dev_steps()`, `_get_update_steps()` or `_get_managed_sync_steps()`, a CI step in `_get_ci_steps()`. Never a call buried in a method           |
| A value (script name, file, branch) | A class-attribute setting with a default, `None` to skip where that makes sense (`lint_script`, `trivyignore_file`, `release_branch`)                                                                  |
| Text in a shipped template          | An editable block for facts only the repo knows, a bakefile value for a structured variation, or a template hook a Space inserts at ("Rules for templates" in `docs/site/bakelib/managed-content.mdx`) |
| A whole template                    | Its entry in `_get_managed_files()`, replaceable with `ManagedFile.from_text(...)`; anything the Space adds goes in after it                                                                           |
| A stack (Python, Node, Rust)        | The `BaseSpace` stack methods (install commands, CI cache paths and key files, CI steps, test matrix, test inputs) feeding shared templates, never a copy per stack                                    |

- A repo changes a step by name (`add`, `replace` and `remove` on `LintSteps`, `SetupDevSteps` and `UpdateSteps`; replace, `del`, add on the CI and managed sync step mappings), so a step bakelib adds later still reaches it. Skipping a parent method with `super(SomeBakelibClass, self)` means a seam is missing.
- A seam's name is public: no repo should import a `_private` name from bakelib to reach it.

## Environment variables

- A **setting** is named `BAKE_NAME`: a user may set it, the site documents it, and it stays stable.
- An **internal variable** is named `_BAKE_NAME`: one bake process sets it for another. It is not documented on the site, may change in any release, and a user never sets it.
- Each internal variable has one `ENV__BAKE_NAME` constant in `src/bake/utils/settings.py`, the only place its string appears. One the launcher reads lives in `_bake_launcher` (which cannot import `bake`) and `settings.py` re-exports it.
- bake strips every inherited `_BAKE_*` variable from the commands it runs (`_prepare_subprocess_env`), so a `ctx.run("bake ...")` or a foreach child never inherits one. The code that starts the intended child passes the variable in `env=` explicitly. The one exception is `_BAKE_NESTED`: `_prepare_subprocess_env` sets it on every command run while this bake is nested, holds the output (a captured run) or runs inside a step, since bake cannot tell which command starts another bake, and other tools ignore it.

## Testing

- With the `mock_ctx` fixture, assert on captured stderr (`capsys`) instead of patching. Dry-run prints every command, so output shows what would run and in what order. Patch only for error paths that would end the test, external services, or complex dependencies.

```python
# Bad: patching run to capture commands
with mock_ctx, patch.object(mock_ctx, "run", side_effect=capture_run):
    utils.setup_tools()

# Good: read the dry-run output
with mock_ctx:
    utils.setup_tools()
err = strip_ansi(capsys.readouterr().err)
assert "git submodule update --init --recursive" in err
```

## Lint checks

- A new lint check of repo files reports through `report_problems` and filters with `gitignored` from `src/bakelib/factories/checks.py`, not its own copies.

## Reference

Read the matching file when working in that area:

- Bakebook class, commands, env vars, context: `src/bake/bakebook/README.md`
- `console` output helpers and colors: `src/bake/ui/README.md`
- Verbosity and logging config (user-facing: `docs/site/usage/logging.mdx`): `src/bake/ui/logger/README.md`
- GitHub Actions caching: `CONTRIBUTING.md`
- Writing a managed-content template (what must be editable, block and hook names, comment markers): "Rules for templates" in `docs/site/bakelib/managed-content.mdx`

## Steering files

A diff that changes a Steering file is reviewed against `docs/agents/steering.md`.
