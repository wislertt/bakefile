import os
import shutil
import statistics
import subprocess
import sys
import time
from pathlib import Path

POC = Path(__file__).resolve().parent
REPO = POC.parents[3]
BAKE = shutil.which("bake")  # the installed bake to compare against
assert BAKE, "bake not on PATH"
# its interpreter, from the console-script shebang
PIPX_PY = Path(BAKE).read_text().splitlines()[0][2:].strip()
V = {
    "current bake": ([BAKE, "--help"], {}),
    "py launcher": ([PIPX_PY, "-I", f"{POC}/launcher.py", "--help"], {}),
    "rust launcher": ([f"{POC}/rlaunch/target/release/rlaunch", "--help"], {}),
    "child only": (
        [f"{REPO}/.venv/bin/python", "-P", "-m", "bake.cli.bake", "--help"],
        {"_BAKE_REINVOKED": "1"},
    ),
    "py launcher, no child": ([PIPX_PY, "-I", f"{POC}/launcher.py"], {"POC_DRY": "1"}),
    "rust launcher, no child": ([f"{POC}/rlaunch/target/release/rlaunch"], {"POC_DRY": "1"}),
}
N = int(sys.argv[1]) if len(sys.argv) > 1 else 15
res = {k: [] for k in V}
for _ in range(N):
    for k, (cmd, extra) in V.items():  # interleaved so machine load hits all variants alike
        t = time.perf_counter()
        r = subprocess.run(cmd, cwd=REPO, env={**os.environ, **extra}, capture_output=True)
        res[k].append(time.perf_counter() - t)
        assert r.returncode == 0, (k, r.stderr[-500:])
for k, xs in res.items():
    xs.sort()
    median, p10, p90 = (
        x * 1000 for x in (statistics.median(xs), xs[len(xs) // 10], xs[len(xs) * 9 // 10])
    )
    print(f"{k:26} median {median:7.0f}ms   p10 {p10:6.0f}   p90 {p90:6.0f}")
