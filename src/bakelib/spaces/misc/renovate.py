from pathlib import Path
from typing import ClassVar

from bakelib.managed_content import ManagedFile
from bakelib.spaces.base import BaseSpace
from bakelib.utils._release_age import ReleaseAgeFile, RenovateReleaseAge, in_days

RENOVATE_CONFIG = ".github/renovate.json5"


class RenovateSpace(BaseSpace):
    files_only: ClassVar[bool] = True
    repo_root_only: ClassVar[bool] = True

    def _get_managed_files(self) -> dict[str, ManagedFile]:
        config = ManagedFile(__package__, "renovate.json5")
        if (days := self.release_age_days) is not None:
            config = config.insert("release_age", f'minimumReleaseAge: "{in_days(days)}",\n')
        return {**super()._get_managed_files(), RENOVATE_CONFIG: config}

    def _get_release_age_files(self, days: int) -> list[ReleaseAgeFile]:
        files = super()._get_release_age_files(days)
        if (config := self._get_managed_files().get(RENOVATE_CONFIG)) is None:
            return files
        age = RenovateReleaseAge(Path(RENOVATE_CONFIG), in_days(days), synced=not config.detached)
        return [*files, age]
