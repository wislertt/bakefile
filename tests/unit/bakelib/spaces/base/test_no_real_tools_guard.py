import pytest

from bake import context

# every command here is harmless if the guard ever lets it through
HARMLESS_BUT_GUARDED = [
    "brew --version",
    "rustup --version",
    "mise upgrade --help",
    "mise install --help",
    "mise trust --help",
    "uv tool upgrade --help",
    "uv python install --help",
    "uv python upgrade --help",
    "uv lock --upgrade --help",
    "uv sync --help",
    "cargo update --help",
    "bun update --help",
    "bun install --help",
    "npm update --help",
    "npm ci --help",
    "pre-commit autoupdate --help",
    "pre-commit install --help",
    "bakefile lock --help",
    "actions-up --help",
    "git submodule update -h",
    "bake --chdir /nowhere post-update --help",
]


@pytest.mark.parametrize("cmd", HARMLESS_BUT_GUARDED)
def test_a_machine_changing_command_is_refused_outside_a_dry_run(
    cmd: str, no_real_platform_tools: list[str]
) -> None:
    with pytest.raises(AssertionError, match="outside a dry run"):
        context(dry_run=False).run(cmd)
    assert no_real_platform_tools == [f"`{cmd}`"]
    # checked above, so the fixture's own teardown check has nothing left to raise
    no_real_platform_tools.clear()


def test_a_machine_changing_command_is_refused_when_one_call_turns_dry_run_off(
    no_real_platform_tools: list[str],
) -> None:
    with pytest.raises(AssertionError, match="outside a dry run"):
        context(dry_run=True).run("brew --version", dry_run=False)
    no_real_platform_tools.clear()


def test_a_dry_run_and_an_ordinary_command_pass_the_guard(
    capsys: pytest.CaptureFixture[str],
) -> None:
    context(dry_run=True).run("mise upgrade")
    result = context(dry_run=False).run("echo ok", capture_output=True, stream=False, echo=False)
    assert "mise upgrade" in capsys.readouterr().err
    assert result.stdout.strip() == "ok"
