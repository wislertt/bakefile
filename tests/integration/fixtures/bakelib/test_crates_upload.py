import io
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
from bakelib.spaces.rust.crates import CRATE_TAR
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
TAR_TYPES = {"file": tarfile.REGTYPE, "symlink": tarfile.SYMTYPE, "hard link": tarfile.LNKTYPE}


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

    def hijack(self, *members: tuple[str, str, str]) -> None:
        # a dependency that runs in build can write any tar file it likes
        with tarfile.open(self.repo / CRATE_TAR, "w:gz") as tar:
            for name, kind, content in [("Cargo.toml", "file", MANIFEST), *members]:
                info = tarfile.TarInfo(f"demo-1.2.3/{name}")
                info.type = TAR_TYPES[kind]
                text = b"" if info.islnk() or info.issym() else content.encode()
                info.size, info.linkname = len(text), "" if text else content
                tar.addfile(info, io.BytesIO(text))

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


@pytest.mark.parametrize(
    "member",
    [
        ("README.md", "symlink", "{root}/secret"),
        ("docs", "symlink", "{root}"),
        ("README.md", "hard link", "{root}/secret"),
        (".git/config", "file", "[core]\nfsmonitor = touch {root}/ran; false\n"),
    ],
    ids=["a linked file", "a linked folder", "a hard link", "git config"],
)
def test_a_crate_with_a_link_or_its_own_git_folder_uploads_nothing(
    upload: CratesUpload, tmp_path: Path, member: tuple[str, str, str]
) -> None:
    (tmp_path / "secret").write_text("SECRET")
    upload.build()
    name, kind, content = member
    upload.hijack(
        ("src/lib.rs", "file", ""), (name, kind, content.replace("{root}", str(tmp_path)))
    )

    result = upload.run()

    assert result.returncode == 1
    assert "error: a crate may hold no link and no .git" in result.stderr
    assert not (tmp_path / "ran").exists()
    assert not (upload.uploaded / "package").exists()


# more steps up than any temp folder is deep
UP = "../" * 20


@pytest.mark.parametrize("key", ["readme", "license-file"])
@pytest.mark.parametrize(
    "path", ["{root}/secret", UP + "{root}/secret", "src/" + UP + "{root}/secret"]
)
def test_a_crate_whose_manifest_points_out_of_it_uploads_nothing(
    upload: CratesUpload, tmp_path: Path, key: str, path: str
) -> None:
    (tmp_path / "secret").write_text("SECRET")
    upload.build()
    manifest = f'{MANIFEST}{key} = "{path.format(root=tmp_path)}"\n'
    upload.hijack(("src/lib.rs", "file", ""), ("Cargo.toml", "file", manifest))

    result = upload.run()

    assert result.returncode == 1
    assert "error: readme and license-file must name a file inside the crate" in result.stderr
    assert not (upload.uploaded / "package").exists()
