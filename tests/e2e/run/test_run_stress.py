import os
import random
from pathlib import Path

import pytest

from tests.utils.run_stress.plan import WAYS, ends
from tests.utils.run_stress.round import play
from tests.utils.startup_e2e import StartupSandbox

SEED_ENV, ROUNDS_ENV = "RUN_STRESS_SEED", "RUN_STRESS_ROUNDS"


@pytest.mark.usefixtures("default_sigint")
@pytest.mark.parametrize("way", WAYS)
def test_a_stop_at_a_random_moment(way: str, sandbox: StartupSandbox, tmp_path: Path) -> None:
    seed = os.environ.get(SEED_ENV) or str(random.randrange(10**6))
    numbers = range(int(os.environ.get(ROUNDS_ENV, "2")))
    seeds = [f"{seed}:{way}:{end}:{number}" for number in numbers for end in ends(way)]
    if ":" in seed:
        if way not in seed.split(":"):
            pytest.skip(f"{SEED_ENV} names a round of another way")
        seeds = [seed for _ in numbers]

    failures = [told for seed in seeds if (told := play(seed, tmp_path, sandbox))]

    again = f"{SEED_ENV}=<a failure's first word> {ROUNDS_ENV}=20 uv run pytest {__file__}"
    assert not failures, "\n\n".join([f"{len(failures)} of {len(seeds)}", *failures, again])
