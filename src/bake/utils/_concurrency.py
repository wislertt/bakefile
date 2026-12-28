import os

from bake.utils.constants import ENV__BAKE_CONCURRENCY_BUDGET


def auto_concurrency() -> int:
    # under foreach, auto takes the share foreach gave this process, not every CPU
    given = os.environ.get(ENV__BAKE_CONCURRENCY_BUDGET, "")
    if given.isdecimal() and int(given) > 0:
        return int(given)
    # process_cpu_count (Python 3.13) counts the CPUs this process may use
    return getattr(os, "process_cpu_count", os.cpu_count)() or 1
