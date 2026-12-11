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

Run it with `bake -b bakebook2 foo-setup` (or any `bakebook2` command, e.g. `bake -b bakebook2 setup-dev -ff`). Remove the TEMP block after evaluation.
