from bakelib.managed_content import ManagedFile
from bakelib.spaces.base import ManagedContentSpace


class RenovateSpace(ManagedContentSpace):
    def _get_managed_files(self) -> dict[str, ManagedFile]:
        return {
            **super()._get_managed_files(),
            ".github/renovate.json5": ManagedFile(__package__, "renovate.json5"),
        }
