import sys

# terminals, process groups and signals as POSIX has them
collect_ignore_glob = ["test_*.py"] if sys.platform == "win32" else []
