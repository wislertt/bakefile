from pathlib import Path

import pytest

from tests.utils.startup_trace import EAGER_IMPORTS, installed_command, run_traced

PLAIN = """\
from bake import Bakebook, console


class Book(Bakebook):
    greeting: str = "hi"


bakebook = Book()


@bakebook.command()
def hello() -> None:
    console.echo(bakebook.greeting)
"""

WITH_INIT_STEPS = """\
from bake import Bakebook, InitStep, Steps, console


class Book(Bakebook):
    greeting: str = "hi"

    def _get_init_steps(self) -> Steps[InitStep]:
        return super()._get_init_steps().add({"shout": InitStep(self._shout, at="set")})

    def _shout(self) -> None:
        self.greeting = self.greeting.upper()


bakebook = Book()


@bakebook.command()
def hello() -> None:
    console.echo(bakebook.greeting)
"""

WITH_LAZY_INIT_STEPS = """\
from bake import Bakebook, LazyInitStep, Steps, console


class Book(Bakebook):
    greeting: str = "hi"

    def _get_lazy_init_steps(self) -> Steps[LazyInitStep]:
        return super()._get_lazy_init_steps().add({"shout": LazyInitStep(self._shout)})

    def _shout(self) -> None:
        self.greeting = self.greeting.upper()


bakebook = Book()


@bakebook.command()
def hello() -> None:
    console.echo(bakebook.greeting)
"""

STEP_ENGINE = "bake.steps"


@pytest.mark.parametrize(
    ("bakefile", "greeting", "loads"),
    [(PLAIN, "hi", False), (WITH_INIT_STEPS, "HI", True), (WITH_LAZY_INIT_STEPS, "HI", True)],
    ids=["plain", "init-steps", "lazy-init-steps"],
)
def test_the_step_engine_loads_only_for_a_bakebook_that_declares_steps(
    tmp_path: Path, bakefile: str, greeting: str, loads: bool
) -> None:
    (tmp_path / "bakefile.py").write_text(bakefile)

    run = run_traced([str(installed_command("bake")), "hello"], cwd=tmp_path, env=EAGER_IMPORTS)

    assert run.result.returncode == 0, run.result.stdout + run.result.stderr
    assert run.result.stdout.strip() == greeting
    modules = run.one("command_start")["modules"]
    assert any(name.startswith(f"{STEP_ENGINE}.") for name in modules) is loads
