import io
import tarfile
import zipfile
from collections.abc import Callable
from pathlib import Path, PurePosixPath, PureWindowsPath

import pytest

from tests.utils import package_leaks
from tests.utils.package_leaks import private_values, refuse_leaks

PRIVATE = {
    "sandbox path": {"/tmp/box-7"},
    "wheel folder": {"/tmp/built/dist"},
    "home folder": {"/Users/ada"},
    "git name": {"Ada Lovelace"},
    "git email": {"ada@example.com"},
}


def _wheel(folder: Path, files: dict[str, str]) -> Path:
    path = folder / "probe-0.0.1-py3-none-any.whl"
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as archive:
        for name, text in files.items():
            archive.writestr(name, text)
    return path


def _tarball(folder: Path, files: dict[str, str]) -> Path:
    path = folder / "probe-0.0.1.crate"
    with tarfile.open(path, "w:gz") as archive:
        for name, text in files.items():
            member = tarfile.TarInfo(name)
            member.size = len(text.encode())
            archive.addfile(member, io.BytesIO(text.encode()))
    return path


both_formats = pytest.mark.parametrize("pack", [_wheel, _tarball], ids=["wheel", "tarball"])
Pack = Callable[[Path, dict[str, str]], Path]


@both_formats
def test_a_package_with_nothing_private_passes(tmp_path: Path, pack: Pack) -> None:
    refuse_leaks([pack(tmp_path, {"probe/a.py": "x = 1\n"})], PRIVATE)


@both_formats
@pytest.mark.parametrize(
    ("kind", "value"), [(kind, value) for kind, values in PRIVATE.items() for value in values]
)
def test_a_leak_names_the_file_and_the_kind_but_not_the_value(
    tmp_path: Path, pack: Pack, kind: str, value: str
) -> None:
    package = pack(tmp_path, {"probe/a.py": "x = 1\n", "probe/b.txt": f"from {value}.\n"})

    with pytest.raises(pytest.fail.Exception) as refused:
        refuse_leaks([package], PRIVATE)

    assert str(refused.value) == f"not uploaded:\n{package.name}: probe/b.txt holds the {kind}"
    assert not refused.value.pytrace


@pytest.mark.parametrize(
    ("name", "masked"),
    [
        ("probe/Users/ada/a.py", "probe<home folder>/a.py"),
        ("Users/ada/a.py", "<home folder>/a.py"),
    ],
)
@pytest.mark.parametrize("text", ["", "/Users/ada"])
def test_a_leak_in_a_file_name_is_masked(tmp_path: Path, name: str, masked: str, text: str) -> None:
    package = _tarball(tmp_path, {name: text})

    with pytest.raises(pytest.fail.Exception) as refused:
        refuse_leaks([package], PRIVATE)

    assert str(refused.value).endswith(f": {masked} holds the home folder")


def test_a_git_name_inside_the_email_masks_the_whole_email(tmp_path: Path) -> None:
    package = _wheel(tmp_path, {"ada@example.com.txt": ""})

    with pytest.raises(pytest.fail.Exception) as refused:
        refuse_leaks([package], {"git name": {"ada"}, "git email": {"ada@example.com"}})

    assert "<git email>.txt holds" in str(refused.value)
    assert "example.com" not in str(refused.value)


def test_a_link_to_a_private_path_is_a_leak(tmp_path: Path) -> None:
    package = tmp_path / "probe-0.0.1.tar.gz"
    link = tarfile.TarInfo("probe/link")
    link.type, link.linkname = tarfile.SYMTYPE, "/tmp/box-7/a"
    with tarfile.open(package, "w:gz") as archive:
        archive.addfile(link)

    with pytest.raises(pytest.fail.Exception, match="probe/link holds the sandbox path"):
        refuse_leaks([package], PRIVATE)


def test_no_package_to_check_fails() -> None:
    with pytest.raises(pytest.fail.Exception, match="no package"):
        refuse_leaks([], PRIVATE)


def test_private_values_are_this_machine_s_paths_and_git_identity(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    identity = {"user.name": {"Ada"}, "user.email": set()}
    monkeypatch.setattr(package_leaks, "_git_value", lambda key, _folder: identity[key])

    wheel = tmp_path / "built" / "bakefile.whl"

    private = private_values(tmp_path / "sandbox", tmp_path, wheel)

    assert str(tmp_path / "sandbox") in private["sandbox path"]
    assert str(wheel.parent) in private["wheel folder"]
    assert str(Path.home()) in private["home folder"]
    assert (private["git name"], private["git email"]) == ({"Ada"}, set())


def test_a_windows_path_is_searched_in_every_form_a_file_writes_it() -> None:
    class ResolvedWindowsPath(PureWindowsPath):
        def resolve(self) -> PureWindowsPath:
            return self

    forms = package_leaks._path_forms(ResolvedWindowsPath(r"C:\Users\ada"))  # ty: ignore[invalid-argument-type]

    assert forms == {r"C:\Users\ada", "C:/Users/ada", r"C:\\Users\\ada", "/Users/ada"}


def test_a_macos_private_path_is_searched_without_its_private_prefix() -> None:
    class ResolvedPath(PurePosixPath):
        def resolve(self) -> PurePosixPath:
            return self

    forms = package_leaks._path_forms(ResolvedPath("/private/var/box"))  # ty: ignore[invalid-argument-type]

    assert forms == {"/private/var/box", "/var/box"}
