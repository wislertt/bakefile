from typing import Annotated

import typer

from bake import command
from bakelib.spaces.base import (
    BaseSpace,
    SetupDevStep,
    SetupDevSteps,
    UpdateStep,
    UpdateSteps,
)


class SubmodulesSpace(BaseSpace):
    def _sync_submodules(self, frozen: bool = False) -> None:
        remote_flag = "" if frozen else " --remote"
        self.ctx.run(f"git submodule update --init --recursive{remote_flag}")

    @command(help="Sync git submodules")
    def sync_submodules(
        self,
        frozen: Annotated[
            bool,
            typer.Option(
                "--frozen",
                help="Skip --remote flag to keep submodule commits",
            ),
        ] = False,
    ) -> None:
        self._sync_submodules(frozen=frozen)

    def _get_update_steps(self, **options: object) -> UpdateSteps:
        update = UpdateStep(
            lambda: self._sync_submodules(frozen=False),
            at="project",
            parallel=True,
            help="Move the git submodules to their remote's latest commit",
        )
        return super()._get_update_steps(**options).add({"submodules-update": update})

    def _get_setup_dev_steps(self, **options: object) -> SetupDevSteps:
        sync = SetupDevStep(
            lambda: self._sync_submodules(frozen=True),
            tier="tools",
            at="tools",
            parallel=True,
            help="Check out the git submodules at their pinned commits",
        )
        return super()._get_setup_dev_steps(**options).add({"submodules-sync": sync})

    def _assert_tools(self) -> None:
        super()._assert_tools()
        self._sync_submodules(frozen=True)
