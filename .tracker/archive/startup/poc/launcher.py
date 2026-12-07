import os
import re
import subprocess
import sys
from pathlib import Path


def find_bakefile(start):
    for d in (start, *start.parents):
        p = d / "bakefile.py"
        if p.is_file():
            return p
    return None


def cached_python():
    # target-Python cache PoC: a path recorded with the mtimes it depends on
    path = os.environ.get("POC_CACHE")
    if not path:
        return None
    import json

    cache = json.loads(Path(path).read_text())
    for stamped, mtime in cache["stamps"].items():
        if os.stat(stamped).st_mtime_ns != mtime:
            return None
    return cache["python"]


def find_target(root):
    r = subprocess.run(["uv", "python", "find", "-v"], cwd=root, capture_output=True, text=True)
    m = re.search(r"Found `[^`]+` at `([^`]+)` \(([^)]+)\)", r.stderr)
    assert m and r.returncode == 0
    return r.stdout.strip()


def main():
    bf = find_bakefile(Path.cwd())
    if bf is None:
        sys.exit("no bakefile")
    head = bf.read_text()
    if re.search(r"(?m)^# /// script$", head):
        sys.exit("inline not covered by poc")
    root = next(d for d in (bf.parent, *bf.parents) if (d / "pyproject.toml").exists())
    target = cached_python() or find_target(root)
    if os.environ.get("POC_DRY"):
        sys.exit(0)
    env = dict(os.environ, _BAKE_REINVOKED="1")
    sys.exit(
        subprocess.run([target, "-P", "-m", "bake.cli.bake", *sys.argv[1:]], env=env).returncode
    )


main()
