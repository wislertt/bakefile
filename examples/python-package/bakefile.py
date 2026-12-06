from bake import command, console
from bakelib import PythonSpace, Step, Steps, params, run_stepped


class MyBakebook(PythonSpace):
    def _get_mise_tools(self) -> set[str]:
        mise_tools = super()._get_mise_tools()
        mise_tools.remove("pipx:bakefile[extras=locked]")
        return mise_tools

    # Override an inherited task: same tests, but stop at the first failure
    def test(self, durations: params.DurationsOption = None) -> None:
        self._test(tests_paths="tests/", extra_args="-x", durations=durations)

    # A project-specific task on top of the space
    @command(help="Build the package into dist/")
    def build(self) -> None:
        self.ctx.run("uv build")

    @command(help="Warm the local caches: a stepped command with a machine lock")
    def warm(
        self,
        plan: params.PlanOption = False,
        verbose: params.StepsVerboseOption = False,
    ) -> None:
        run_stepped(self.ctx, "warm", self._get_warm_steps, plan=plan, verbose=verbose)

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
