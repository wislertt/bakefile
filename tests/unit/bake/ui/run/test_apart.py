import time

import pytest

from bake.ui.run.apart import apart


def test_what_a_slow_job_apart_raises_is_raised_to_its_caller() -> None:
    def job() -> None:
        # longer than one slice of the wait
        time.sleep(0.15)
        raise OSError("no screen")

    with pytest.raises(OSError, match="no screen"):
        apart(job)
