from bake import command, console
from bakelib._params import BdVersionOption, BuildVersionOption, DeployVersionOption
from bakelib.bakebooks.misc import BaseServiceUtils
from bakelib.spaces.base import BaseSpace


class BaseVersionedServiceSpace(BaseServiceUtils, BaseSpace):
    @command(help="Build the service")
    def build(self, version: BuildVersionOption = None) -> None:
        _ = version
        self._command_not_available("build")

    @command(help="Deploy the service")
    def deploy(self, version: DeployVersionOption = None) -> None:
        _ = version
        self._command_not_available("deploy")

    @command(help="Build and deploy the service")
    def bd(self, version: BdVersionOption = None) -> None:
        resolved = self._determine_new_version(version)
        console.cmd(self._bake_command(f"build --version {resolved}"))
        self.build(version=resolved)
        console.cmd(self._bake_command(f"deploy --version {resolved}"))
        self.deploy(version=resolved)
