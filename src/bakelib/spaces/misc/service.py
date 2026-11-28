from bake import BakebookMixin, command, console
from bakelib.spaces.base import BaseSpace
from bakelib.spaces.base._core import command_not_available


class ServiceSpaceMixin(BakebookMixin):
    service_name: str | None = None

    @command(help="Build the service")
    def build(self) -> None:
        command_not_available("build")

    @command(help="Deploy the service")
    def deploy(self):
        command_not_available("deploy")

    @command(help="Verify deployment succeeded and is healthy")
    def assert_deploy(self):
        command_not_available("assert-deploy")

    @command(help="Destroy the service")
    def destroy(self):
        command_not_available("destroy")

    @command(help="Build and deploy the service")
    def bd(self):
        console.cmd("bake build")
        self.build()
        console.cmd("bake deploy")
        self.deploy()


class BaseServiceSpace(ServiceSpaceMixin, BaseSpace): ...
