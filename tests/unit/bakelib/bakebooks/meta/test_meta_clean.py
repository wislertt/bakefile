from pathlib import Path

import pytest

from bake import context
from bakelib import BaseSpace, MetaBakebook
from bakelib.bakebooks.meta import SubBakebook


class SpaceFirst(BaseSpace, MetaBakebook):
    pass


class MetaFirst(MetaBakebook, BaseSpace):
    pass


class CleansEverything(BaseSpace, MetaBakebook):
    def _get_default_exclude_patterns(self) -> set[str]:
        return set()


@pytest.fixture
def repo(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.chdir(tmp_path)
    return tmp_path


def write(root: Path, *paths: str) -> None:
    for path in paths:
        (root / path).parent.mkdir(parents=True, exist_ok=True)
        (root / path).write_text("", encoding="utf-8")


def clean(
    bakebook: BaseSpace,
    root: Path,
    ignored: list[str],
    monkeypatch: pytest.MonkeyPatch,
    remove_all: bool = False,
    exclude_patterns: list[str] | None = None,
) -> set[str]:
    write(root, *ignored)
    monkeypatch.setattr(
        "bakelib.bakebooks.misc.clean.list_git_clean_candidates", lambda _ctx: ignored
    )
    with context(chdir=root):
        bakebook.clean(exclude_patterns=exclude_patterns, remove_all=remove_all)
    return {path for path in ignored if (root / path).exists()}


@pytest.mark.parametrize("space", [SpaceFirst, MetaFirst])
def test_root_clean_keeps_the_folders_of_its_sub_bakebooks(
    space: type[SpaceFirst | MetaFirst], repo: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    write(repo, "services/web/bakefile.py", "infra/bakefile.py")
    ignored = [
        "services/web/node_modules/pkg.js",
        "services/web/.env.sit",
        "infra/target/app",
        "services/cache.log",
        "lib/infra/out.log",
        "build/out",
        ".env",
    ]

    kept = clean(
        space(sub_bakebooks=["services/*", SubBakebook("infra")]), repo, ignored, monkeypatch
    )

    assert kept == {
        "services/web/node_modules/pkg.js",
        "services/web/.env.sit",
        "infra/target/app",
        ".env",
    }


@pytest.mark.parametrize(
    ("entry", "bakefile", "in_sub", "beside_sub"),
    [
        ("tools/tasks.py", "tools/tasks.py", "tools/out.log", "tool/out.log"),
        ("app[[]1]", "app[1]/bakefile.py", "app[1]/out.log", "app1/out.log"),
        ("./apps/../apps/web/", "apps/web/bakefile.py", "apps/web/out.log", "apps/out.log"),
        ("#app", "#app/bakefile.py", "#app/out.log", "app/out.log"),
        # nested: the sub-bakebook of a sub-bakebook lies in the outer one's folder
        ("group", "group/bakefile.py", "group/inner/out.log", "inner/out.log"),
    ],
)
def test_root_clean_keeps_only_the_folder_an_entry_names(
    entry: str,
    bakefile: str,
    in_sub: str,
    beside_sub: str,
    repo: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    write(repo, bakefile)

    kept = clean(SpaceFirst(sub_bakebooks=[entry]), repo, [in_sub, beside_sub], monkeypatch)

    assert kept == {in_sub}


@pytest.mark.parametrize("entry", [".", "other.py", "../sibling", "..", "apps/nope", "none/*"])
def test_an_entry_without_a_folder_of_its_own_in_the_repo_changes_nothing(
    entry: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = tmp_path / "root"
    write(tmp_path, "bakefile.py", "sibling/bakefile.py", "root/bakefile.py", "root/other.py")
    monkeypatch.chdir(root)

    kept = clean(
        SpaceFirst(sub_bakebooks=[entry]), root, ["build/out", "apps/out.log", ".env"], monkeypatch
    )

    assert kept == {".env"}


def test_a_symlinked_sub_bakebook_keeps_the_folder_it_points_to(
    repo: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    write(repo, "packages/web/bakefile.py")
    (repo / "web").symlink_to(repo / "packages" / "web", target_is_directory=True)

    kept = clean(
        SpaceFirst(sub_bakebooks=["web"]),
        repo,
        ["packages/web/out.log", "packages/out.log"],
        monkeypatch,
    )

    assert kept == {"packages/web/out.log"}


def test_clean_all_and_an_override_clean_the_sub_bakebooks_too(
    repo: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    write(repo, "web/bakefile.py")
    ignored = ["web/out.log"]

    assert not clean(SpaceFirst(sub_bakebooks=["web"]), repo, ignored, monkeypatch, remove_all=True)
    assert not clean(CleansEverything(sub_bakebooks=["web"]), repo, ignored, monkeypatch)


@pytest.mark.parametrize("folder", ["web [x]", "web"])
def test_a_typed_exclude_keeps_its_own_meaning_beside_a_protected_folder(
    folder: str, repo: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    write(repo, f"{folder}/bakefile.py")

    kept = clean(
        SpaceFirst(sub_bakebooks=["web*"]),
        repo,
        [f"{folder}/out.log", "web x/out.log", "junk"],
        monkeypatch,
        exclude_patterns=[f"/{folder}", "/web [x]"],
    )

    assert kept == {f"{folder}/out.log", "web x/out.log"}


def test_taking_a_folder_out_of_the_default_excludes_cleans_it(
    repo: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    class CleansPackages(BaseSpace, MetaBakebook):
        def _get_default_exclude_patterns(self) -> set[str]:
            subs = {f"/{folder.as_posix()}" for folder in Path().glob("packages/*")}
            return super()._get_default_exclude_patterns() - subs

    write(repo, "packages/web [x]/bakefile.py", "infra/bakefile.py")

    kept = clean(
        CleansPackages(sub_bakebooks=["packages/*", "infra"]),
        repo,
        ["packages/web [x]/out.log", "packages/web [x]/.env", "infra/out.log"],
        monkeypatch,
    )

    assert kept == {"packages/web [x]/.env", "infra/out.log"}
