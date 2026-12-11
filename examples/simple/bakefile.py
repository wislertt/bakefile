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
from pathlib import Path

import typer

from bake import Bakebook, Step, Steps, command, console, params, stepped_command

logger = logging.getLogger(__name__)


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

    @stepped_command(help="Warm the local caches: a stepped command with a machine lock")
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
                "index-pages": Step(
                    lambda: self.ctx.run("sleep 0.5 && echo 'pages indexed'"), parallel=True
                ),
                "index-assets": Step(
                    lambda: self.ctx.run("sleep 0.5 && echo 'assets indexed'"), parallel=True
                ),
                "verify": Step(lambda: self.ctx.run("echo 'cache verified'")),
            }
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
