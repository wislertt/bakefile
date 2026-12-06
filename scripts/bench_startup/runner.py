import contextlib
import io
import json
import os
import subprocess
import sys
import tarfile
import tempfile
import time
from collections.abc import Callable, Generator, Sequence
from dataclasses import dataclass, field
from pathlib import Path

from bake import console
from scripts.bench_startup.analysis import interleave, phase_durations, split_importtime, spread
from scripts.bench_startup.scenarios import SCENARIOS, Scenario
from tests.utils.startup_trace import REPO_ROOT, run_traced

WORK_DIR = Path(tempfile.gettempdir()) / "bake-bench-startup"
POC_LAUNCHER = REPO_ROOT / ".tracker" / "startup" / "poc" / "launcher.py"
PYTHON = f"{sys.version_info.major}.{sys.version_info.minor}"
# a run must resolve its fixture's Python, not the venv the bench happens to run in
_UNSET = ("VIRTUAL_ENV", "CONDA_PREFIX", "UV_PROJECT_ENVIRONMENT", "PYTHONPATH")

PLAIN_BAKEFILE = """\
from bake import Bakebook, command, console


class MyBakebook(Bakebook):
    greeting: str = "hello"

    @command()
    def hello(self) -> None:
        console.echo(self.greeting)


bakebook = MyBakebook()
"""

BAKELIB_BAKEFILE = """\
from bake import command, console
from bakelib import PythonLibSpace


class MyBakebook(PythonLibSpace):
    @command()
    def hello(self) -> None:
        console.echo("hello")


bakebook = MyBakebook()
"""


def _uv(*args: str, cwd: Path | None = None) -> str:
    with clean_environ():
        result = subprocess.run(["uv", *args], cwd=cwd, capture_output=True, text=True, check=False)
    if result.returncode != 0:
        raise RuntimeError(f"uv {' '.join(args)} failed:\n{result.stderr}")
    return result.stdout.strip()


@contextlib.contextmanager
def clean_environ() -> Generator[None]:
    saved = {name: os.environ.pop(name) for name in _UNSET if name in os.environ}
    try:
        yield
    finally:
        os.environ.update(saved)


@dataclass
class Build:
    spec: str
    key: str
    source: Path | None = None
    version: str | None = None
    # local sources keep the version 0.0.0, so uv would reuse a stale build
    refresh: tuple[str, ...] = ()
    venv: Path = field(init=False)

    def __post_init__(self) -> None:
        self.venv = WORK_DIR / "builds" / self.key

    def executable(self, name: str) -> Path:
        return self.venv / ("Scripts" if sys.platform == "win32" else "bin") / name

    @property
    def python(self) -> Path:
        return self.executable("python.exe" if sys.platform == "win32" else "python")

    def requirement(self) -> str:
        if self.source is not None:
            return f"bakefile[lib] @ {self.source.as_uri()}"
        return f"bakefile[lib]=={self.version}" if self.version else "bakefile[lib]"

    def dependency(self) -> tuple[str, str]:
        if self.source is None:
            return f'"bakefile[lib]=={self.version}"', ""
        return '"bakefile[lib]"', f'bakefile = {{ path = "{self.source.as_posix()}" }}'


def _git(*args: str) -> bytes:
    return subprocess.run(["git", *args], cwd=REPO_ROOT, capture_output=True, check=True).stdout


def resolve_build(spec: str) -> Build:
    refresh = ("--reinstall-package", "bakefile", "--refresh-package", "bakefile")
    if spec == "checkout":
        return Build(spec, "checkout", source=REPO_ROOT, refresh=refresh)
    if spec == "release" or spec.startswith("release:"):
        version = spec.partition(":")[2] or None
        return Build(spec, f"release-{version or 'latest'}", version=version)
    if spec.startswith("ref:"):
        sha = _git("rev-parse", f"{spec[4:]}^{{commit}}").decode().strip()
        source = WORK_DIR / "src" / sha[:12]
        if not source.exists():
            archive = _git("archive", "--format=tar", sha)
            with tarfile.open(fileobj=io.BytesIO(archive)) as tar:
                tar.extractall(source, filter="data")
        return Build(spec, f"ref-{sha[:12]}", source=source)
    raise ValueError(f"Unknown build {spec!r}: use checkout, release[:<version>] or ref:<git-ref>")


def prepare_build(build: Build) -> None:
    if not build.python.exists():
        _uv("venv", "--quiet", "--python", PYTHON, str(build.venv))
    _uv(
        "pip",
        "install",
        "--quiet",
        "--python",
        str(build.python),
        *build.refresh,
        build.requirement(),
    )
    if build.source is None and build.version is None:
        build.version = subprocess.run(
            [build.python, "-c", "import importlib.metadata as m; print(m.version('bakefile'))"],
            capture_output=True,
            text=True,
            check=True,
        ).stdout.strip()


def _inline(build: Build, body: str) -> str:
    dep, source = build.dependency()
    sources = f"#\n# [tool.uv.sources]\n# {source}\n" if source else ""
    header = (
        f'# /// script\n# requires-python = "=={PYTHON}.*"\n# dependencies = [{dep}]\n'
        f"{sources}# ///\n\n"
    )
    return header + body


def _project(path: Path, build: Build, body: str) -> None:
    dep, source = build.dependency()
    sources = f"\n[tool.uv.sources]\n{source}\n" if source else ""
    path.mkdir(parents=True, exist_ok=True)
    (path / "pyproject.toml").write_text(
        f'[project]\nname = "bench"\nversion = "0"\nrequires-python = "=={PYTHON}.*"\n'
        f"dependencies = [{dep}]\n{sources}"
    )
    (path / "bakefile.py").write_text(body)
    _uv("sync", "--quiet", *build.refresh, cwd=path)


def _script(path: Path, build: Build) -> None:
    path.mkdir(parents=True, exist_ok=True)
    (path / "bakefile.py").write_text(_inline(build, PLAIN_BAKEFILE))
    (path / "bakefile.py.lock").unlink(missing_ok=True)
    _uv("lock", "--quiet", "--script", "bakefile.py", cwd=path)
    _uv("sync", "--quiet", "--script", "bakefile.py", *build.refresh, cwd=path)


@dataclass(frozen=True)
class Fixture:
    cwd: Path
    env: dict[str, str] = field(default_factory=dict)
    reset: Callable[[], object] = lambda: None


def prepare_fixture(build: Build, name: str) -> Fixture:
    root = WORK_DIR / "fixtures" / build.key / name
    if name == "repo":
        return Fixture(REPO_ROOT)
    if name == "project":
        _project(root, build, PLAIN_BAKEFILE)
    elif name == "bakelib":
        _project(root, build, BAKELIB_BAKEFILE)
    elif name in {"inline", "venv"}:
        _script(root, build)
        if name == "venv":
            link = root / ".venv"
            return Fixture(root, reset=lambda: link.unlink(missing_ok=True))
    elif name == "global":
        _script(root / "config", build)
        (root / "cwd").mkdir(exist_ok=True)
        return Fixture(root / "cwd", env={"BAKE_CONFIG_DIR": str(root / "config")})
    elif name == "init":
        root.mkdir(parents=True, exist_ok=True)
        return Fixture(root, reset=lambda: (root / "bakefile.py").unlink(missing_ok=True))
    elif name == "add-inline":
        root.mkdir(parents=True, exist_ok=True)
        return Fixture(root, reset=lambda: (root / "bakefile.py").write_text(PLAIN_BAKEFILE))
    return Fixture(root)


@dataclass(frozen=True)
class Variant:
    label: str
    commands: dict[str, list[str]]
    fixtures: dict[str, Fixture]
    env: dict[str, str] = field(default_factory=dict)

    def argv(self, scenario: Scenario) -> list[str]:
        program, *rest = scenario.argv
        return [*self.commands[program], *rest]


def build_variant(build: Build, scenarios: Sequence[Scenario]) -> Variant:
    fixtures = {s.fixture: prepare_fixture(build, s.fixture) for s in scenarios}
    commands = {name: [str(build.executable(name))] for name in ("bake", "bakefile")}
    return Variant(build.key, commands, fixtures)


def _write_python_cache(fixture: Fixture) -> Path:
    python = _uv("python", "find", cwd=fixture.cwd)
    stamped = [fixture.cwd / "bakefile.py", fixture.cwd / "uv.lock"]
    stamped.append(Path(python).parent.parent / "pyvenv.cfg")
    cache = fixture.cwd / "python-cache.json"
    stamps = {str(p): p.stat().st_mtime_ns for p in stamped if p.exists()}
    cache.write_text(json.dumps({"python": python, "stamps": stamps}))
    return cache


def cache_poc_variants(build: Build, scenarios: Sequence[Scenario]) -> list[Variant]:
    if not all(s.project_level for s in scenarios):
        raise ValueError("--cache-poc covers project-level scenarios only: project, help, bakelib")
    plain = build_variant(build, scenarios)
    launcher = {"bake": [str(build.python), "-I", str(POC_LAUNCHER)]}
    cached = {
        name: Fixture(f.cwd, {**f.env, "POC_CACHE": str(_write_python_cache(f))}, f.reset)
        for name, f in plain.fixtures.items()
    }
    return [
        Variant(f"bake ({build.key})", plain.commands, plain.fixtures),
        Variant("poc launcher", launcher, plain.fixtures),
        Variant("poc launcher + cache", launcher, cached),
    ]


def _run(variant: Variant, scenario: Scenario, extra_env: dict[str, str] | None = None):
    fixture = variant.fixtures[scenario.fixture]
    fixture.reset()
    with clean_environ():
        spawned = time.time()
        run = run_traced(
            variant.argv(scenario), cwd=fixture.cwd, env={**fixture.env, **(extra_env or {})}
        )
        exited = time.time()
    if run.result.returncode != 0:
        raise RuntimeError(
            f"{variant.label} {scenario.name} exited {run.result.returncode}:\n"
            f"{run.result.stderr[-2000:]}"
        )
    durations = phase_durations(run.lines, spawned=spawned, exited=exited)
    return {"total": exited - spawned, **durations}, run.result.stderr


def _ms(seconds: float) -> str:
    return f"{seconds * 1000:7.0f}"


def report(scenario: Scenario, variants: Sequence[Variant], samples: dict[str, list[dict]]) -> None:
    phases: list[str] = []
    for label in samples:
        for run in samples[label]:
            phases.extend(p for p in run if p not in phases)
    width = max(len(p) for p in phases) + 2
    header = "".join(f" | {v.label[:19]:>19}" for v in variants)
    console.echo(f"\n{scenario.name}: {scenario.help}")
    console.echo(f"{'phase (ms)':<{width}}{header}")
    console.echo(f"{'':<{width}}" + f" | {'median':>7}{'p10':>6}{'p90':>6}" * len(variants))
    for phase in phases:
        cells = []
        for v in variants:
            values = [run[phase] for run in samples[v.label] if phase in run]
            if values:
                s = spread(values)
                cells.append(f" | {_ms(s.median)}{_ms(s.p10)[1:]}{_ms(s.p90)[1:]}")
            else:
                cells.append(f" | {'-':>19}")
        console.echo(f"{phase:<{width}}" + "".join(cells))


def run_importtime(variant: Variant, scenario: Scenario, out_dir: Path) -> None:
    _, stderr = _run(variant, scenario, {"PYTHONPROFILEIMPORTTIME": "1"})
    out_dir.mkdir(parents=True, exist_ok=True)
    roles = ["first", "reinvoked", "process3", "process4"]
    for role, text in zip(roles, split_importtime(stderr), strict=False):
        path = out_dir / f"{scenario.name}-{variant.label}-{role}.txt".replace(" ", "_")
        path.write_text(text)
        console.echo(f"importtime: tuna {path}")


def bench(
    scenario_names: Sequence[str],
    *,
    rounds: int,
    build_a: str,
    build_b: str,
    importtime: Path | None,
    cache_poc: bool,
) -> None:
    names = list(SCENARIOS) if "all" in scenario_names else list(scenario_names)
    unknown = [n for n in names if n not in SCENARIOS]
    if unknown:
        raise ValueError(f"Unknown scenario(s) {unknown}: choose from {list(SCENARIOS)} or all")
    scenarios = [SCENARIOS[n] for n in names]
    if not cache_poc and build_a == build_b:
        raise ValueError("--build-a and --build-b name the same build")
    console.echo(f"Preparing builds and fixtures in {WORK_DIR}")
    builds = [resolve_build(spec) for spec in ([build_b] if cache_poc else [build_a, build_b])]
    for build in builds:
        prepare_build(build)
    if cache_poc:
        variants = cache_poc_variants(builds[0], scenarios)
    else:
        variants = [build_variant(build, scenarios) for build in builds]
    for scenario in scenarios:
        # one untimed round warms the disk cache and compiles bytecode
        for variant in variants:
            _run(variant, scenario)
        samples: dict[str, list[dict]] = {v.label: [] for v in variants}
        for variant in interleave(variants, rounds=rounds):
            samples[variant.label].append(_run(variant, scenario)[0])
        if rounds:
            report(scenario, variants, samples)
        if importtime is not None:
            for variant in variants:
                run_importtime(variant, scenario, importtime)
