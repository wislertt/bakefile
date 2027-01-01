import os
import shutil
import subprocess
import sys
import tarfile
from collections.abc import Mapping
from pathlib import Path

import pytest
import yaml

from bake.cli.common.context import context
from bakelib import RustLibSpace, ZervFlowGitHubActionsSpace
from bakelib.spaces.base import DeployJob
from bakelib.spaces.github_actions.zerv_flow import ZERV_FLOW
from tests.utils.stepped import invoke

CARGO = shutil.which("cargo")
pytestmark = [
    pytest.mark.skipif(CARGO is None, reason="cargo is not installed"),
    pytest.mark.skipif(sys.platform == "win32", reason="the upload job runs on Linux"),
]
# it packs what `cargo publish` would upload, and uploads nothing
FAKE_CARGO = f"""\
#!/bin/bash
if [ "$1" = publish ]; then
    echo "$PWD" > "$UPLOADED/ran-in"
    shift
    set -- package "$@" --offline --target-dir "$UPLOADED"
fi
exec "{CARGO}" "$@"
"""
MANIFEST = """\
[package]
name = "demo"
version = "1.2.3"
edition = "2021"
description = "A demo"
license = "MIT"
"""
RUNS_CONFIGURE = """\
fn main() {
    assert!(std::process::Command::new("./configure").status().unwrap().success());
}
"""
CRATE = {
    "Cargo.toml": MANIFEST,
    "src/lib.rs": "",
    "build.rs": RUNS_CONFIGURE,
    "configure": "#!/bin/sh\n",
    ".env.example": "A=1\n",
    "templates/.gitignore": "*.log\n",
    "templates/kept.log": "",
}


class DeploysCrate(RustLibSpace, ZervFlowGitHubActionsSpace):
    bake_manage_content = True
    zerv_flow = ZERV_FLOW

    def _get_deploy_jobs(self) -> list[DeployJob]:
        return [DeployJob("cd", "crates")]


class CratesUpload:
    def __init__(self, root: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        self.repo = root / "repo"
        self.uploaded = root / "uploaded"
        fakes = root / "bin"
        for folder in (self.repo, self.uploaded, fakes):
            folder.mkdir()
        (fakes / "cargo").write_text(FAKE_CARGO)
        (fakes / "cargo").chmod(0o755)
        monkeypatch.setenv("PATH", f"{fakes}{os.pathsep}{os.environ['PATH']}")
        monkeypatch.setenv("UPLOADED", str(self.uploaded))
        monkeypatch.setenv("RUNNER_TEMP", str(root))
        monkeypatch.chdir(self.repo)
        for name, text in CRATE.items():
            path = self.repo / name
            path.parent.mkdir(exist_ok=True)
            path.write_text(text)
        (self.repo / "configure").chmod(0o755)
        for command in (["init", "-q"], ["add", "-Af"]):
            subprocess.run(["git", *command], check=True)

    def build(self) -> None:
        args = ["deploy", "--registry", "crates", "--version", "1.2.3", "--tier", "pre-deploy"]
        result = invoke(DeploysCrate(), args, context(chdir=self.repo))
        assert result.exit_code == 0, result.output

    def hand_over(self) -> None:
        # upload-artifact drops dotfiles and modes, which one tar file keeps
        for path in (self.repo / "dist").rglob("*"):
            if path.name.startswith("."):
                path.unlink()
            elif path.is_file():
                path.chmod(0o644)

    def run(self) -> subprocess.CompletedProcess[str]:
        with context(chdir=self.repo):
            DeploysCrate().managed_content_sync()
        jobs = yaml.safe_load(Path(".github/workflows/cd.yml").read_text())["jobs"]
        (script,) = [s["run"] for s in jobs["deploy-crates"]["steps"] if s["name"] == "publish"]
        # GitHub runs `shell: bash` with these options
        return subprocess.run(
            ["bash", "--noprofile", "--norc", "-eo", "pipefail", "-c", script],
            capture_output=True,
            text=True,
            check=False,
        )

    def modes(self) -> Mapping[str, int]:
        (crate,) = (self.uploaded / "package").glob("*.crate")
        with tarfile.open(crate) as tar:
            return {member.name.partition("/")[2]: member.mode for member in tar.getmembers()}


@pytest.fixture
def upload(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> CratesUpload:
    return CratesUpload(tmp_path, monkeypatch)


def test_the_upload_job_ships_the_files_and_modes_that_build_verified(
    upload: CratesUpload,
) -> None:
    upload.build()
    upload.hand_over()

    result = upload.run()

    assert result.returncode == 0, result.stdout + result.stderr
    shipped = upload.modes()
    assert shipped.keys() >= CRATE.keys()
    assert shipped["configure"] == 0o755
    assert shipped["src/lib.rs"] == 0o644
    # cargo reads .cargo/ and rustup reads rust-toolchain.toml from the folder they run in
    assert (upload.uploaded / "ran-in").read_text().strip() == str(upload.repo)
