import math
import os
from pathlib import Path

from bake.utils.constants import ENV__BAKE_CONCURRENCY_BUDGET

CPU_QUOTA_FILE = Path("/sys/fs/cgroup/cpu.max")


def auto_concurrency() -> int:
    # under foreach, auto takes the share foreach gave this process, not every CPU
    given = os.environ.get(ENV__BAKE_CONCURRENCY_BUDGET, "")
    if given.isdecimal() and int(given) > 0:
        return int(given)
    return _usable_cpus()


# the CPUs this process may use, which an affinity can make fewer than the computer has
def _usable_cpus() -> int:
    if count := getattr(os, "process_cpu_count", None):
        return count() or 1
    # Python 3.11 and 3.12
    if affinity := getattr(os, "sched_getaffinity", None):
        return len(affinity(0)) or 1
    return os.cpu_count() or 1


# a container such as `docker run --cpus=2` still counts every CPU of its host
def _cpu_quota() -> float:
    try:
        quota, period = CPU_QUOTA_FILE.read_text(encoding="utf-8").split()
        return int(quota) / int(period)
    except (OSError, ValueError, ZeroDivisionError):
        # no such file outside Linux, and "max" means no limit
        return math.inf


# for work beside a user: the CPUs that are free now, up to half of them
def considerate_concurrency() -> int:
    given = max(1, int(min(auto_concurrency(), _usable_cpus(), _cpu_quota())))
    try:
        load = os.getloadavg()[0]
    except (AttributeError, OSError):
        # Windows has no load average
        return min(2, given)
    free = int((os.cpu_count() or 1) - load)
    return max(min(2, given), min(given // 2, free))
