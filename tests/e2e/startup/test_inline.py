from pathlib import Path

import pytest

from tests.utils.startup_e2e import (
    MANY_SCRIPT_ENVS_WARNING,
    MATRIX_BAKEFILE,
    STARTUP_BAKEFILE,
    RunCell,
    StartupSandbox,
    build_inline,
    drop_package,
    echoed,
    gut,
    many_script_envs,
    script_env_of,
    script_envs,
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


def test_bake_runs_a_healthy_inline_bakefile(
    inline: Path, sandbox: StartupSandbox, run_cell: RunCell
) -> None:
    run = run_cell(["bake", "hello"], cwd=inline.parent)

    assert run.result.returncode == 0, run.result.stderr
    assert run.result.stdout.count("Hello world!") == 1
    assert run.one("resolved", "reinvoked")["bakefile"] == str(inline)
    _ran_in(run, script_env_of(sandbox, inline))
    # uv python find --script, the package probe, the re-invocation
    assert len(run.uv_python_finds) == 1
    assert len(run.subprocesses("probe")) == 1
    assert len(run.subprocesses("reinvoke")) == 1
    assert len(run.subprocesses()) == 3
    assert "Re-syncing" not in run.result.stderr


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
    uv_commands = [" ".join(argv[1:3]) for argv in run.subprocesses("uv")]
    assert uv_commands == ["python find", "sync --script", "lock --script", "python find"]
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
    assert run.result.stderr.count("is broken (cannot find bake). Re-syncing.") == 1
    _ran_in(run, env)
    assert ["sync", "--script"] in [argv[1:3] for argv in run.subprocesses("uv")]
    assert len(run.subprocesses("reinvoke")) == 1


@ubuntu_only
def test_bake_heals_an_inline_environment_missing_a_dependency(
    own_sandbox: StartupSandbox, run_cell: RunCell
) -> None:
    bakefile = build_inline(own_sandbox, own_sandbox.root / "missing", bakefile=MATRIX_BAKEFILE)
    [env] = script_envs(own_sandbox)
    # bake itself stays, so the probe before the switch passes and the re-invoked run fails
    drop_package(env, "rich")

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

    # today the frozen re-sync keeps the stale lock, so the run fails once, with one clear error
    assert run.result.returncode == 1
    assert "Hello world!" not in run.result.stdout
    assert run.result.stderr.count("Failed to load bakebook after dependency sync") == 1
    assert run.result.stderr.count("No module named 'iniconfig'") == 1
    assert run.result.stderr.count(echoed("uv sync --script bakefile.py --frozen")) == 1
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


def test_bake_syncs_an_inline_environment_to_a_changed_lock(
    own_sandbox: StartupSandbox, run_cell: RunCell
) -> None:
    bakefile = build_inline(
        own_sandbox, own_sandbox.root / "relocked", bakefile=PRINTS_INICONFIG_VERSION, sync=False
    )
    lock = bakefile.with_name("bakefile.py.lock")
    checkouts: dict[str, tuple[str, str]] = {}
    for version in ("2.0.0", "2.1.0"):
        own_sandbox.run(
            ["uv", "add", "--script", "bakefile.py", f"iniconfig=={version}"], cwd=bakefile.parent
        )
        own_sandbox.run(["uv", "lock", "--script", "bakefile.py"], cwd=bakefile.parent)
        checkouts[version] = (bakefile.read_text("utf-8"), lock.read_text("utf-8"))

    # the lock moves up, then back down, as a pull and a checkout of an older commit do
    for version in ("2.0.0", "2.1.0", "2.0.0"):
        header, locked = checkouts[version]
        bakefile.write_text(header, encoding="utf-8")
        lock.write_text(locked, encoding="utf-8")

        run = run_cell(["bake", "iniconfig-version"], cwd=bakefile.parent, sandbox=own_sandbox)

        assert run.result.returncode == 0, run.result.stderr
        assert run.result.stdout.count(f"iniconfig {version}") == 1
        assert "Re-syncing" not in run.result.stderr

    # an unchanged lock costs no sync: uv python find, the package probe, the re-invocation
    run = run_cell(["bake", "iniconfig-version"], cwd=bakefile.parent, sandbox=own_sandbox)
    assert len(run.subprocesses()) == 3
    assert len(script_envs(own_sandbox)) == 1
