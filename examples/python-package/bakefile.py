from typing import Any

from bake import Step, Steps, command, console, stepped_command
from bakelib import PythonSpace, TestStep, TestTier


class MyBakebook(PythonSpace):
    def _get_mise_tools(self) -> set[str]:
        mise_tools = super()._get_mise_tools()
        mise_tools.remove("pipx:bakefile[extras=locked]")
        return mise_tools

    # Change an inherited step: same tests, but stop at the first failure
    def _pytest_step(
        self, tests_paths: str, *, tier: TestTier, **test_options: Any
    ) -> TestStep:
        return super()._pytest_step(
            tests_paths, tier=tier, extra_args="-x", **test_options
        )

    # A project-specific task on top of the space
    @command(help="Build the package into dist/")
    def build(self) -> None:
        self.ctx.run("uv build")

    @stepped_command(help="Warm local caches: a stepped command with a machine lock")
    def warm(self) -> Steps[Step]:
        return self._get_warm_steps()

    def _get_warm_steps(self) -> Steps[Step]:
        return Steps(
            {
                # every bake process on the machine shares the cache, so one fills it at a time
                "fill-cache": Step(
                    lambda: self.ctx.run("sleep 1 && echo 'cache filled'"),
                    machine_lock="examples-cache",
                ),
                "compile-bytecode": Step(
                    lambda: self.ctx.run("sleep 0.5 && echo 'bytecode compiled'"),
                    parallel=True,
                ),
                "collect-tests": Step(
                    lambda: self.ctx.run("sleep 0.5 && echo 'tests collected'"),
                    parallel=True,
                ),
                "verify": Step(lambda: self.ctx.run("echo 'cache verified'")),
            }
        )

    # fails on purpose, so the foreach demo has a real failure to show
    @command(help="Check the package is ready to release")
    def check(self) -> None:
        console.error(
            "python-package is not ready to release: version 0.1.0 is unreleased",
        )
        raise SystemExit(1)


bakebook = MyBakebook()


@bakebook.command()
def hello(name: str = "world"):
    console.echo(f"Hello {name}!")
