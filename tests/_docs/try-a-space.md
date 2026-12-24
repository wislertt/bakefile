# Trying a Space for real (`bakebook2` pattern)

Unit tests mock commands; real UX needs a real `bake` run. Add a temporary second bakebook at the bottom of `bakefile.py`, a subclass of the Space under test that exposes its private steps:

```python
# TEMP: try <Space> for real (remove after evaluation)
class Trybook(SomeSpace[str | None]):
    @command(name="foo-setup", help="Run only the foo part of setup-dev")
    def foo_setup(self) -> None:
        self._ensure_foo()


bakebook2 = Trybook()
```

Run it with `bake -b bakebook2 foo-setup` (or any `bakebook2` command, e.g. `bake -b bakebook2 setup-dev -f`). Remove the TEMP block after evaluation.

## In a scratch or downstream repo

Use another repo when the behaviour depends on what that repo loads, such as a minimal `PythonSpace` bakefile that imports less than this repo's `bakefile.py`, or a downstream project's own managed files.

- Install this checkout into the other repo's `.venv`. From a git worktree, `uv pip install -e "<worktree>[lib]"` fails with `Empty field is not allowed for PEP508`; install from `git archive HEAD` unpacked into a temp folder instead.
- To try a MetaBakebook, the root and each SubBakebook each need a `.venv` with this checkout installed (a uv workspace has one shared `.venv`).
- In a downstream clone, run `bake update -f --exclude uv-upgrade`. Its `uv-upgrade` step would reinstall the locked bakefile over yours.
