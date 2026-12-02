from dataclasses import dataclass
from typing import Literal

CiPhase = Literal["before_tools", "after_install", "after_test"]
CiWorkflow = Literal["test", "pre-commit"]


@dataclass(frozen=True)
class CiStep:
    phase: CiPhase
    text: str
    workflows: frozenset[CiWorkflow] = frozenset({"test", "pre-commit"})
    secrets: frozenset[str] = frozenset()
