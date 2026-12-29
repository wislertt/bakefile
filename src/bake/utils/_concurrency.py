import os

from bake.utils.constants import ENV__BAKE_CONCURRENCY_BUDGET


def auto_concurrency() -> int:
    # under foreach, auto takes the share foreach gave this process, not every CPU
    given = os.environ.get(ENV__BAKE_CONCURRENCY_BUDGET, "")
    if given.isdecimal() and int(given) > 0:
        return int(given)
    # process_cpu_count (Python 3.13) counts the CPUs this process may use
    return getattr(os, "process_cpu_count", os.cpu_count)() or 1


# for work beside a user: the CPUs that are free now, up to half of them
def considerate_concurrency() -> int:
    given = auto_concurrency()
    try:
        load = os.getloadavg()[0]
    except (AttributeError, OSError):
        # Windows has no load average
        return min(2, given)
    free = int((os.cpu_count() or 1) - load)
    return max(min(2, given), min(given // 2, free))
