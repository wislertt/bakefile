import typer

from bake import Bakebook, command, console


def _command_not_available(command_name: str) -> None:
    console.error(f"Command '{command_name}' is not available")
    raise typer.Exit(1)


class BaseServiceUtils(Bakebook):
    service_name: str | None = None

    @command(help="Build the service")
    def build(self) -> None:
        _command_not_available("build")

    @command(help="Deploy the service")
    def deploy(self) -> None:
        _command_not_available("deploy")

    @command(help="Verify deployment succeeded and is healthy")
    def assert_deploy(self) -> None:
        _command_not_available("assert-deploy")

    @command(help="Destroy the service")
    def destroy(self) -> None:
        _command_not_available("destroy")

    @command(help="Build and deploy the service")
    def bd(self) -> None:
        console.cmd("bake build")
        self.build()
        console.cmd("bake deploy")
        self.deploy()
