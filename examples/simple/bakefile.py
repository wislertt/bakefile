# /// script
# requires-python = ">=3.14"
# dependencies = [
#     "bakefile[lib]>=0.0.0",
# ]
#
# [tool.uv.sources]
# bakefile = { path = "../../", editable = true }
# ///

import logging
from collections.abc import Generator
from contextlib import contextmanager
from pathlib import Path

import typer

from bake import Bakebook, Step, Steps, command, console, params, stepped_command

logger = logging.getLogger(__name__)

WARM_MARKER = ".warm-marker"


class MyBakebook(Bakebook):
    foo_url: str = "https://example.com"

    @command()
    def foo(self):
        console.echo(f"Doing foo with {self.foo_url}")

    @command()
    def update(
        self,
        fast: params.FastOption = 0,
        verbose: params.VerboseBoolOption = False,
    ) -> None:
        _ = fast, verbose
        self.ctx.run("bakefile lock --upgrade")
        self.ctx.run("bakefile sync")

    @stepped_command(
        help="Warm the local caches: a stepped command with a machine lock and a context"
    )
    def warm(self) -> Steps[Step]:
        return self._get_warm_steps()

    @contextmanager
    def _warm_marker(self) -> Generator[None]:
        self.ctx.run(f"touch {WARM_MARKER}")
        try:
            yield
        finally:
            self.ctx.run(f"rm -f {WARM_MARKER}")

    def _get_warm_steps(self) -> Steps[Step]:
        steps = Steps(
            {
                # every bake process on the machine shares the cache, so one fills it at a time
                "fill-cache": Step(
                    lambda: self.ctx.run("sleep 1 && echo 'cache filled'"),
                    machine_lock="examples-cache",
                    at="fill",
                ),
                "index-pages": Step(
                    lambda: self.ctx.run(f"sleep 0.5 && ls {WARM_MARKER} && echo 'pages indexed'"),
                    parallel=True,
                    at="index",
                ),
                "index-assets": Step(
                    lambda: self.ctx.run(f"sleep 0.5 && ls {WARM_MARKER} && echo 'assets indexed'"),
                    parallel=True,
                    at="index",
                ),
                "verify": Step(lambda: self.ctx.run("echo 'cache verified'"), at="verify"),
            },
            phases=("fill", "index", "verify"),
        )
        return steps.add_context(
            "warm-marker",
            self._warm_marker,
            phases=("index",),
            help="Create a marker file the index steps read, then remove it",
        )

    @command(help="Check the example's config")
    def check(self) -> None:
        console.echo(f"foo_url is set to {self.foo_url}")


bakebook = MyBakebook()


@bakebook.command(name="hello")
def hello(name: str = typer.Option("world", help="Name to greet")) -> None:
    logger.debug(f"Hello {name}!")
    logger.info(f"Hello {name}!")
    logger.warning(f"Hello {name}!")
    logger.error(f"Hello {name}!")
    console.echo(f"Hello {name}!")


@bakebook.command()
def cwd() -> None:
    console.out.print(Path.cwd())
