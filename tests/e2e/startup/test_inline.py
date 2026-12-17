import shutil
from pathlib import Path

import pytest

from tests.utils.startup_e2e import (
    MANY_SCRIPT_ENVS_WARNING,
    MATRIX_BAKEFILE,
    STARTUP_BAKEFILE,
    RunCell,
    StartupSandbox,
    build_inline,
    gut,
    many_script_envs,
    script_env_of,
    script_envs,
    site_packages,
    ubuntu_only,
)
from tests.utils.startup_trace import TracedRun


@pytest.fixture(scope="module")
def inline(sandbox: StartupSandbox) -> Path:
    return build_inline(sandbox, sandbox.root / "inline", bakefile=MATRIX_BAKEFILE)


def _ran_in(run: TracedRun, env: Path) -> None:
    command_start = run.one("command_start")
    assert command_start["role"] == "reinvoked"
    assert Path(command_start["prefix"]).resolve() == env.resolve()


def _uv_commands(run: TracedRun) -> list[str]:
    return [" ".join(argv[1:3]) for argv in run.subprocesses("uv")]


def test_bake_runs_a_healthy_inline_bakefile(
    inline: Path, sandbox: StartupSandbox, run_cell: RunCell
) -> None:
    run = run_cell(["bake", "hello"], cwd=inline.parent)

    assert run.result.returncode == 0, run.result.stderr
    assert run.result.stdout.count("Hello world!") == 1
    assert run.one("resolved", "reinvoked")["bakefile"] == str(inline)
    _ran_in(run, script_env_of(sandbox, inline))
    assert _uv_commands(run) == ["sync --script"]
    assert len(run.subprocesses("reinvoke")) == 1
    assert len(run.subprocesses()) == 2
    assert run.result.stderr == ""


@ubuntu_only
def test_bake_warns_once_about_many_script_envs_for_an_inline_bakefile(
    inline: Path, sandbox: StartupSandbox, run_cell: RunCell
) -> None:
    run = run_cell(["bake", "hello"], cwd=inline.parent, env=many_script_envs(sandbox))

    assert run.result.returncode == 0, run.result.stderr
    assert run.result.stderr.count(MANY_SCRIPT_ENVS_WARNING) == 1
    assert run.result.stdout.count("Hello world!") == 1


@ubuntu_only
def test_bakefile_prints_using_once_for_an_inline_bakefile(
    inline: Path, sandbox: StartupSandbox, run_cell: RunCell
) -> None:
    run = run_cell(["bakefile", "env", "greeting"], cwd=inline.parent)

    assert run.result.returncode == 0, run.result.stderr
    assert run.result.stdout.splitlines()[-1] == "hi"
    assert run.result.stderr.count(f"Using: {inline}") == 1
    command_start = run.one("command_start", "reinvoked")
    assert Path(command_start["prefix"]).resolve() == script_env_of(sandbox, inline).resolve()


def test_bake_builds_a_fresh_inline_environment(
    own_sandbox: StartupSandbox, run_cell: RunCell
) -> None:
    bakefile = build_inline(
        own_sandbox, own_sandbox.root / "fresh", bakefile=MATRIX_BAKEFILE, sync=False
    )

    run = run_cell(["bake", "hello"], cwd=bakefile.parent, sandbox=own_sandbox)

    assert run.result.returncode == 0, run.result.stderr
    assert run.result.stdout.count("Hello world!") == 1
    assert (bakefile.parent / "bakefile.py.lock").is_file()
    [env] = script_envs(own_sandbox)
    _ran_in(run, env)
    assert _uv_commands(run) == ["lock --script", "sync --script"]
    assert len(run.subprocesses("reinvoke")) == 1
    assert "Re-syncing" not in run.result.stderr


def test_bake_heals_a_gutted_inline_environment(
    own_sandbox: StartupSandbox, run_cell: RunCell
) -> None:
    bakefile = build_inline(own_sandbox, own_sandbox.root / "gutted", bakefile=MATRIX_BAKEFILE)
    [env] = script_envs(own_sandbox)
    gut(env)

    run = run_cell(["bake", "hello"], cwd=bakefile.parent, sandbox=own_sandbox)

    assert run.result.returncode == 0, run.result.stderr
    assert run.result.stdout.count("Hello world!") == 1
    _ran_in(run, env)
    assert _uv_commands(run) == ["sync --script"]
    assert len(run.subprocesses("reinvoke")) == 1


@ubuntu_only
def test_bake_heals_an_inline_environment_missing_a_dependency(
    own_sandbox: StartupSandbox, run_cell: RunCell
) -> None:
    bakefile = build_inline(own_sandbox, own_sandbox.root / "missing", bakefile=MATRIX_BAKEFILE)
    [env] = script_envs(own_sandbox)
    # the dist-info stays, so uv sync trusts it and only the re-invoked run finds the gap
    shutil.rmtree(site_packages(env) / "rich")

    run = run_cell(["bake", "hello"], cwd=bakefile.parent, sandbox=own_sandbox)

    assert run.result.returncode == 0, run.result.stderr
    assert run.result.stdout.count("Hello world!") == 1
    assert run.result.stderr.count("(cannot import bake.cli.bake). Re-syncing.") == 1
    assert "Re-invoked CLI failed" not in run.result.stderr
    assert len(run.subprocesses("reinvoke")) == 2
    command_start = run.one("command_start")
    assert Path(command_start["prefix"]).resolve() == env.resolve()


@ubuntu_only
def test_bake_reports_an_inline_header_ahead_of_its_lock(
    sandbox: StartupSandbox, run_cell: RunCell
) -> None:
    bakefile = build_inline(sandbox, sandbox.root / "stale", bakefile=MATRIX_BAKEFILE)
    envs_before = script_envs(sandbox)
    # a dependency added to the header by hand, without `bakefile lock`
    header, body = bakefile.read_text(encoding="utf-8").split("# ///\n", 1)
    header = header.replace('#     "bakefile",\n', '#     "bakefile",\n#     "iniconfig",\n')
    bakefile.write_text(f"{header}# ///\nimport iniconfig\n{body}", encoding="utf-8")

    run = run_cell(["bake", "hello"], cwd=bakefile.parent)

    assert run.result.returncode == 1
    assert "Hello world!" not in run.result.stdout
    assert run.result.stderr.count("No module named 'iniconfig'") == 1
    assert "lists the package, then run `bakefile lock`" in run.result.stderr
    assert _uv_commands(run) == ["sync --script"]
    assert "uv sync" not in run.result.stderr
    assert script_envs(sandbox) == envs_before
    assert len(run.subprocesses("reinvoke")) == 1


PRINTS_INICONFIG_VERSION = (
    STARTUP_BAKEFILE
    + """

@bakebook.command()
def iniconfig_version():
    from importlib.metadata import version

    console.echo(f"iniconfig {version('iniconfig')}")
"""
)


def test_an_inline_environment_follows_its_lock(
    own_sandbox: StartupSandbox, run_cell: RunCell
) -> None:
    bakefile = build_inline(
        own_sandbox, own_sandbox.root / "relocked", bakefile=PRINTS_INICONFIG_VERSION, sync=False
    )
    lock = bakefile.with_name("bakefile.py.lock")
    subfolder = bakefile.parent / "sub"
    subfolder.mkdir()
    checkouts: dict[str, tuple[str, str]] = {}
    for version in ("2.0.0", "2.1.0"):
        own_sandbox.run(
            ["uv", "add", "--script", "bakefile.py", f"iniconfig=={version}"], cwd=bakefile.parent
        )
        own_sandbox.run(["uv", "lock", "--script", "bakefile.py"], cwd=bakefile.parent)
        checkouts[version] = (bakefile.read_text("utf-8"), lock.read_text("utf-8"))

    def bake_prints(version: str, cwd: Path) -> None:
        header, locked = checkouts[version]
        bakefile.write_text(header, encoding="utf-8")
        lock.write_text(locked, encoding="utf-8")
        run = run_cell(["bake", "iniconfig-version"], cwd=cwd, sandbox=own_sandbox)
        assert run.result.returncode == 0, run.result.stderr
        assert run.result.stdout.count(f"iniconfig {version}") == 1
        assert _uv_commands(run) == ["sync --script"]

    bake_prints("2.0.0", bakefile.parent)
    added = run_cell(
        ["bakefile", "pip", "install", "pluggy"], cwd=bakefile.parent, sandbox=own_sandbox
    )
    assert added.result.returncode == 0, added.result.stderr

    bake_prints("2.1.0", bakefile.parent)
    bake_prints("2.0.0", subfolder)

    [env] = script_envs(own_sandbox)
    assert (site_packages(env) / "pluggy").is_dir(), "bake removed what bakefile pip installed"


REPAIR_THE_LOCK = "out of date, run `bakefile lock`. If uv cannot read it, delete it first."


def test_a_failed_sync_stops_bake_but_not_the_repair_commands(
    sandbox: StartupSandbox, run_cell: RunCell
) -> None:
    bakefile = build_inline(sandbox, sandbox.root / "unsyncable", bakefile=MATRIX_BAKEFILE)
    lock = bakefile.with_name("bakefile.py.lock")
    lock.write_text("not a lock\n", encoding="utf-8")

    run = run_cell(["bake", "hello"], cwd=bakefile.parent)

    assert run.result.returncode == 2
    assert "Hello world!" not in run.result.stdout
    assert run.result.stderr.count("`uv sync --script bakefile.py` failed") == 1
    assert run.result.stderr.count("Failed to parse `uv.lock`") == 1
    assert run.result.stderr.count(REPAIR_THE_LOCK) == 1
    assert _uv_commands(run) == ["sync --script"]
    assert run.subprocesses("reinvoke") == []

    for argv in (
        ["bake", "-vv", "hello"],
        ["bakefile", "which"],
        ["bakefile", "env", "greeting"],
        ["bakefile", "find-python"],
        ["bakefile", "run", "bake"],
        ["bakefile", "pip", "list"],
        ["bakefile", "venv"],
    ):
        stopped = run_cell(argv, cwd=bakefile.parent)
        assert stopped.result.returncode == 2, argv
        assert stopped.result.stderr.count(REPAIR_THE_LOCK) == 1, argv
        assert "add-inline" not in stopped.result.stdout, argv

    shown = run_cell(["bakefile", "--help"], cwd=bakefile.parent)
    assert shown.result.returncode == 0, shown.result.stderr
    synced = run_cell(["bakefile", "sync"], cwd=bakefile.parent)
    assert "uv sync --script bakefile.py  exit 2" in synced.result.stderr
    lock.unlink()
    locked = run_cell(["bakefile", "lock"], cwd=bakefile.parent)
    assert locked.result.returncode == 0, locked.result.stderr
    assert run_cell(["bake", "hello"], cwd=bakefile.parent).result.returncode == 0


@ubuntu_only
def test_the_repair_advice_fixes_a_lock_made_for_another_python(
    sandbox: StartupSandbox, run_cell: RunCell
) -> None:
    bakefile = build_inline(sandbox, sandbox.root / "outdated", bakefile=MATRIX_BAKEFILE)
    text = bakefile.read_text(encoding="utf-8")
    [requires] = [line for line in text.splitlines() if line.startswith("# requires-python")]
    bakefile.write_text(text.replace(requires, '# requires-python = ">=3.14"'), encoding="utf-8")
    sandbox.run(["uv", "lock", "--script", "bakefile.py"], cwd=bakefile.parent)
    bakefile.write_text(text.replace(requires, '# requires-python = "==3.12.*"'), encoding="utf-8")

    run = run_cell(["bake", "hello"], cwd=bakefile.parent)
    assert run.result.returncode == 2
    assert run.result.stderr.count(REPAIR_THE_LOCK) == 1

    locked = run_cell(["bakefile", "lock"], cwd=bakefile.parent)
    assert locked.result.returncode == 0, locked.result.stderr
    run = run_cell(["bake", "hello"], cwd=bakefile.parent)
    assert run.result.returncode == 0, run.result.stderr


@pytest.mark.parametrize("source", ["environment", "uv.toml"])
def test_bake_stops_when_uv_keeps_no_cache(
    source: str, sandbox: StartupSandbox, run_cell: RunCell
) -> None:
    bakefile = build_inline(sandbox, sandbox.root / f"no-cache-{source}", bakefile=MATRIX_BAKEFILE)
    if source == "uv.toml":
        bakefile.with_name("uv.toml").write_text("no-cache = true\n", encoding="utf-8")

    run = run_cell(
        ["bake", "hello"],
        cwd=bakefile.parent,
        env={"UV_NO_CACHE": "1"} if source == "environment" else None,
    )

    assert run.result.returncode == 1
    assert "Hello world!" not in run.result.stdout
    assert run.result.stderr.count("Unset UV_NO_CACHE, or remove `no-cache`") == 1
    assert "Traceback" not in run.result.stderr


def test_bake_stops_on_an_inline_header_without_bakefile_until_add_inline_repairs_it(
    sandbox: StartupSandbox, run_cell: RunCell
) -> None:
    bakefile = sandbox.root / "no-bakefile" / "bakefile.py"
    bakefile.parent.mkdir()
    header = "# /// script\n# dependencies = []\n# ///\n"
    bakefile.write_text(f"{header}{STARTUP_BAKEFILE}", encoding="utf-8")

    run = run_cell(["bake", "hello"], cwd=bakefile.parent)

    assert run.result.returncode == 1
    assert "Hello world!" not in run.result.stdout
    assert run.result.stderr.count("'bakefile' dependency is missing") == 1
    assert run.subprocesses() == []

    for args in (["--help"], ["lock", "--help"], ["sync", "--help"], ["add-inline"]):
        repair = run_cell(["bakefile", *args], cwd=bakefile.parent)
        assert repair.result.returncode == 0, repair.result.stderr
    assert "bakefile[lib]" in bakefile.read_text(encoding="utf-8")
