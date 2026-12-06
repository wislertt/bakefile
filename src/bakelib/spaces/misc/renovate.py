from typing import ClassVar

from bakelib.managed_content import ManagedFile
from bakelib.spaces.base import BaseSpace


class RenovateSpace(BaseSpace):
    files_only: ClassVar[bool] = True
    repo_root_only: ClassVar[bool] = True

    def _get_managed_files(self) -> dict[str, ManagedFile]:
        return {
            **super()._get_managed_files(),
            ".github/renovate.json5": ManagedFile(__package__, "renovate.json5"),
        }
