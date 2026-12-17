import shutil
from pathlib import Path

import pytest
import typer

from bake.cli.common.context import context
from bake.ui.logger import strip_ansi
from bakelib.spaces.github_actions.space import GitHubActionsSpace


@pytest.fixture
def untrusted_mise_repo(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    # fails rather than skips, so this never stops running unnoticed
    assert shutil.which("mise") is not None, "mise is not on PATH"
    # mise trusts every config in CI, and MISE_YES would record the trust
    for name in ("CI", "GITHUB_ACTIONS", "CONTINUOUS_INTEGRATION", "MISE_YES"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("MISE_TRUSTED_CONFIG_PATHS", str(tmp_path / "elsewhere"))
    # keeps mise's trust store, which records trust, out of the user's home
    monkeypatch.setenv("MISE_STATE_DIR", str(tmp_path / "mise-state"))
    repo = tmp_path / "repo"
    repo.mkdir()
    # mise asks for trust only for a config that sets env, hooks or templates
    (repo / "mise.toml").write_text('[env]\nFOO = "bar"\n\n[tools]\nactionlint = "1.7.12"\n')
    monkeypatch.chdir(repo)
    return repo


def test_lint_fails_naming_the_mise_error_when_mise_config_is_untrusted(
    untrusted_mise_repo: Path, capsys: pytest.CaptureFixture
) -> None:
    with (
        context(chdir=untrusted_mise_repo, dry_run=True),
        pytest.raises(typer.Exit) as exc_info,
    ):
        GitHubActionsSpace().lint(no_tiers=True, include=["pending-migrations"])

    assert exc_info.value.exit_code != 0
    assert "not trusted" in strip_ansi(capsys.readouterr().err)
