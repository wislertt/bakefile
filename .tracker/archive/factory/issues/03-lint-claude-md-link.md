# 03: `bake lint` checks the `CLAUDE.md` link

Status: resolved
Blocked by: 02

Spec: [../spec.md](../spec.md), user story 21 and "`AGENTS.md` shape".

## What to build

A fast lint check owned by `BaseFactory`: `bake lint` fails when `.claude/CLAUDE.md` is missing, is a regular file, or is a link to anything other than `../AGENTS.md`, and the message names `bake mc sync --force` as the fix. Today only `mc sync` looks at the link.

## Acceptance criteria

- [x] Main seam: one test per broken state (missing, regular file, wrong target) and one passing.
- [x] Live: on a scratch Factory repo, delete the link, `bake lint` fails naming the check; replace it with a regular file, fails; `bake mc sync --force`, lint passes. Output in Comments.
- [x] Perf: `bake lint` wall time, trunk first; fail on more than 0.2 s added. Numbers in Comments.
- [x] Factories docs page mentions the check.

## Comments

### Implementation (factory-03)

- `src/bakelib/factories/core.py`: `BaseFactory._get_lint_steps()` adds `claude-md-link` (`tier="fast"`, `at="pre-format"`, `parallel=True`, gated by `_if_managed`, so it sits beside `managed-content-drift`); `_check_claude_md_link()` reuses `CLAUDE_MD`, `CLAUDE_MD_TARGET`, `AGENTS_MD`, prints one error line and exits `EXIT_ERROR` (2).
- Messages: `.claude/CLAUDE.md: missing`, `a regular file, not a link to AGENTS.md`, `a link to <target>, not to AGENTS.md`, each followed by `; run `bake mc sync --force` to link it to AGENTS.md`.
- Tests: `tests/unit/bakelib/factories/test_factory.py::TestLintClaudeMdLink` (missing, regular file, wrong target, passing; skipped on Windows like `TestClaudeMdLink`), through `MyBakebook().lint`. `tests/unit/bakelib` all pass (2421).
- Docs: `docs/site/bakelib/factories.mdx` (the `.claude/CLAUDE.md` bullet names the step), `docs/site/bakelib/spaces.mdx` lint-step tables (`pre-format` row, `BaseFactory` row).
- Windows: a checkout without `core.symlinks` turns the committed link into a text file, which the check reports as a regular file. Lint CI runs on ubuntu only, so left as is.

### Live

Scratch git repo `/tmp/bf03-live`, `class MyBakebook(LocalMarkdownTrackerFactory, BaseFactory)`, `bake_manage_content = True`, after `bake mc sync` and a commit (step rows other than `claude-md-link` trimmed):

```
$ bake lint
✓ claude-md-link         0.0s
✓ lint  6 passed in 0.3s
(exit 0)
$ rm .claude/CLAUDE.md && bake lint
✗ .claude/CLAUDE.md: missing; run `bake mc sync --force` to link it to AGENTS.md
✗ claude-md-link         exit 2  0.0s
✗ lint  5 passed, 1 failed in 0.1s
    ✗ claude-md-link (exit 2)
(exit 1)
$ echo "# my own" > .claude/CLAUDE.md && bake lint
✗ .claude/CLAUDE.md: a regular file, not a link to AGENTS.md; run `bake mc sync --force` to link it to AGENTS.md
✗ claude-md-link         exit 2  0.0s
✗ lint  5 passed, 1 failed in 0.1s
    ✗ claude-md-link (exit 2)
(exit 1)
$ bake mc sync --force
✓ managed content up to date
✓ .claude/CLAUDE.md: linked to AGENTS.md
$ bake lint
✓ claude-md-link         0.0s
✓ lint  6 passed in 0.2s
(exit 0)
$ ls -l .claude/CLAUDE.md
.claude/CLAUDE.md -> ../AGENTS.md
```

### Perf

`bake lint` wall time (subprocess, `capture_output`), trunk = `factory` @ `f31e5f0a` first, same venv with only `core.py` swapped:

| Repo                       | Trunk median (min-max) | Branch median (min-max) |
| -------------------------- | ---------------------- | ----------------------- |
| scratch Factory repo, n=15 | 0.551 s (0.432-0.710)  | 0.501 s (0.451-0.552)   |
| bakefile, n=5              | 1.815 s (1.788-2.315)  | 2.024 s (1.737-2.078)   |

No measurable cost on the scratch repo (the step itself reports 0.0 s); well under the 0.2 s budget. bakefile does not use `BaseFactory` until ticket 04, so the step is not planned there and its difference is run-to-run noise (overlapping ranges).
