import pytest

from bake.ui.run.apart import apart


# the thread of its own is not seen by the caller
def test_what_a_job_apart_raises_is_raised_to_its_caller() -> None:
    def job() -> None:
        raise OSError("no screen")

    with pytest.raises(OSError, match="no screen"):
        apart(job)
