import json
import shutil
from pathlib import Path

import pytest

from bake.ui import run
from bakelib.utils._mise import _strip_mise_options

# concrete versions: avoids network version resolution, fake package names are fine
REAL_MISE_TOOLS = {
    "bun": "1.2.3",
    "node": "20",
    "pipx:bakefile[extras=locked]": "0.5.0",
    "pipx:psf/black[extras=jupyter]": "24.0.0",
    "npm:@antfu/ni": "1.0.0",
    "github:BurntSushi/ripgrep[bin=rg]": "14.0.3",
    "aqua:BurntSushi/ripgrep": "14.0.3",
    "cargo:some-tool": "1.0.0",
}


@pytest.mark.skipif(shutil.which("mise") is None, reason="mise not installed")
def test_strip_matches_real_mise_list_keys(tmp_path: Path) -> None:
    lines = ["[tools]"]
    lines += [f'"{tool}" = "{version}"' for tool, version in REAL_MISE_TOOLS.items()]
    (tmp_path / "mise.toml").write_text("\n".join(lines) + "\n")

    result = run(
        ["mise", "list", "--local", "--json"],
        cwd=tmp_path,
        capture_output=True,
        stream=False,
        echo=False,
        # mise refuses to parse config files outside trusted paths
        env={"MISE_TRUSTED_CONFIG_PATHS": str(tmp_path / "mise.toml")},
    )
    assert result.returncode == 0, result.stderr
    reported_keys = set(json.loads(result.stdout))

    stripped_keys = {_strip_mise_options(tool) for tool in REAL_MISE_TOOLS}
    assert stripped_keys == reported_keys
