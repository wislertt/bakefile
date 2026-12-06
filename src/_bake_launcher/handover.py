from dataclasses import dataclass

from _bake_launcher.resolution import BakefileResolution
from _bake_launcher.target_python import TargetPythonLookup


@dataclass(frozen=True)
class Handover:
    resolution: BakefileResolution
    lookup: TargetPythonLookup | None = None
