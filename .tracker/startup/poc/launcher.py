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


def main():
    bf = find_bakefile(Path.cwd())
    if bf is None:
        sys.exit("no bakefile")
    head = bf.read_text()
    if re.search(r"(?m)^# /// script$", head):
        sys.exit("inline not covered by poc")
    root = next(d for d in (bf.parent, *bf.parents) if (d / "pyproject.toml").exists())
    r = subprocess.run(["uv", "python", "find", "-v"], cwd=root, capture_output=True, text=True)
    m = re.search(r"Found `[^`]+` at `([^`]+)` \(([^)]+)\)", r.stderr)
    target = r.stdout.strip()
    assert m and r.returncode == 0
    if os.environ.get("POC_DRY"):
        sys.exit(0)
    env = dict(os.environ, _BAKE_REINVOKED="1")
    sys.exit(
        subprocess.run([target, "-P", "-m", "bake.cli.bake", *sys.argv[1:]], env=env).returncode
    )


main()
