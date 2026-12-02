from collections.abc import Callable
from dataclasses import dataclass
from typing import Literal

LintTier = Literal["fast", "slow"]


@dataclass(frozen=True)
class LintStep:
    run: Callable[[], object]
    tier: LintTier = "slow"
