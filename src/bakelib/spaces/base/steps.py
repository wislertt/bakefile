from collections.abc import Callable
from dataclasses import dataclass
from typing import Literal

CiPhase = Literal["before_tools", "after_install", "after_test"]
CiWorkflow = Literal["test", "pre-commit"]
LintTier = Literal["fast", "slow"]


@dataclass(frozen=True)
class CiStep:
    phase: CiPhase
    text: str
    workflows: frozenset[CiWorkflow] = frozenset({"test", "pre-commit"})
    secrets: frozenset[str] = frozenset()


@dataclass(frozen=True)
class LintStep:
    run: Callable[[], object]
    tier: LintTier = "slow"
