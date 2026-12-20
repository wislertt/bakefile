import shutil
from pathlib import Path

import pytest

from bake.cli.common.context import context
from bake.ui.logger import strip_ansi
from bakelib.utils._mise import NODE, NODE_SPEC, NPM_BACKEND_PREFIX, add_missing_mise_tools

NPM_OXFMT = f"{NPM_BACKEND_PREFIX}oxfmt"


@pytest.fixture
def nvm_pinned_repo(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    # fails rather than skips, so this never stops running unnoticed
    assert shutil.which("mise") is not None, "mise is not on PATH"
    monkeypatch.setenv("MISE_STATE_DIR", str(tmp_path / "mise-state"))
    # an exact pin resolves without the network
    monkeypatch.setenv("MISE_OFFLINE", "1")
    repo = tmp_path / "repo"
    repo.mkdir()
    (repo / ".mise.toml").write_text(f'[tools]\n"{NPM_OXFMT}" = "latest"\n')
    (repo / ".node-version").write_text("20.0.0\n")
    monkeypatch.chdir(repo)
    return repo


@pytest.mark.parametrize(
    ("enabled_tools", "adds_node"),
    [(NODE, False), ("", True)],
    ids=["mise-reads-node-version", "mise-ignores-node-version"],
)
def test_adds_node_only_when_mise_does_not_read_the_repo_pin(
    enabled_tools: str,
    adds_node: bool,
    nvm_pinned_repo: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setenv("MISE_IDIOMATIC_VERSION_FILE_ENABLE_TOOLS", enabled_tools)

    ctx = context(chdir=nvm_pinned_repo, dry_run=True)
    with ctx:
        add_missing_mise_tools(ctx, {NPM_OXFMT})

    assert (f"mise use '{NODE_SPEC}'" in strip_ansi(capsys.readouterr().err)) is adds_node
