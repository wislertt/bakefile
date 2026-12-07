<!-- managed by bakefile; edit only the parts marked "editable" -->

<!-- (editable) this repo's own instructions, down to "Agent skills" -->

# AGENTS.md

**bakefile** is a Python task runner (Make/Justfile alternative) that uses OOP for task reuse, and manages tasks for any project type. Two CLIs: `bake` runs tasks from `bakefile.py`; `bakefile` manages bakefile.py files and their environments.

## Read before working

- Vocabulary: `docs/reference/GLOSSARY.md` and the Shared glossary, both listed in `GLOSSARY-MAP.md`. Why things are the way they are: `docs/adr/`.
- Architecture and load flow: `docs/reference/architecture.md`.
- Bakebook class, commands, env vars, context: `src/bake/bakebook/README.md`. Console output helpers: `src/bake/ui/README.md`. Logging config: `src/bake/ui/logger/README.md`.
- GitHub Actions caching: `CONTRIBUTING.md`.
- Before writing or changing a managed-content template: "Rules for templates" in `docs/site/bakelib/managed-content.mdx`.
- Before writing tests: `tests/README.md`.
- Commands: `bake --help` (`bake lint`, `bake test`, `bake test-integration`).

## Working rules

- Run targeted tests (`uv run pytest <path>::<test> -v`) during development. The full suite takes about 80 seconds; the developer runs `bake test` before committing.
- Write no docstrings, not even placeholders; the developer adds them where needed.
- Do not commit automatically.
- When working from a task list, do exactly the task named (e.g. "1.1") and stop for review.

## Trying a Space for real (`bakebook2` pattern)

Unit tests mock commands; real UX needs a real `bake` run. Add a temporary second bakebook at the bottom of `bakefile.py`, a subclass of the Space under test that exposes its private steps:

```python
# TEMP: try <Space> for real (remove after evaluation)
class Trybook(SomeSpace[str | None]):
    @command(name="foo-setup", help="Run only the foo part of setup-dev")
    def foo_setup(self) -> None:
        self._ensure_foo()


bakebook2 = Trybook()
```

Run it with `bake -b bakebook2 foo-setup` (or any `bakebook2` command, e.g. `bake -b bakebook2 setup-dev -ff`). Remove the TEMP block after evaluation.

## Agent skills

### Issue tracker

Local markdown under `.tracker/` (committed), never `.scratch/`. See `docs/agents/issue-tracker.md`.

### Triage labels

Default vocabulary (`needs-triage`, `needs-info`, `ready-for-agent`, `ready-for-human`, `wontfix`). See `docs/agents/triage-labels.md`.

### Domain docs

Multi-context: `GLOSSARY-MAP.md` lists this repo's own glossaries and the Shared glossary, which bake manages; add new terms to this repo's own glossary. See `docs/agents/domain.md`.

### Steering files

Read `CODING_STANDARDS.md` before writing code or reviewing a diff. For a retro (`/retro` or any retrospective), follow "Running a retro" in `docs/agents/steering.md` instead of a skill's default of reviewing the current session. After an Implement, Automated review or review-fix run, write Retro notes as `docs/agents/steering.md` says before you open a PR or resolve a ticket. Read that file too before editing a Steering file.
