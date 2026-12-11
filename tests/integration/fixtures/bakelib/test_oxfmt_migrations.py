import json
import shutil
import subprocess
import textwrap
from collections.abc import Iterator
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import pytest
import typer

from bake import context
from bake.ui import run
from bake.ui.logger import strip_ansi
from bakelib.managed_content import ManagedFile
from bakelib.spaces.base import BaseSpace

MIGRATIONS = ["apply-migrations"]
WITH_SYNC = ["apply-migrations", "managed-content-sync"]

# the managed oxfmt.config.ts template's settings
MANAGED = {"semi": False, "tabWidth": 4, "trailingComma": "es5", "printWidth": 105}
ROOT = {"semi": False, "tabWidth": 4, "printWidth": 120}
PRETTIER = {"semi": False, "tabWidth": 4, "singleQuote": True}
# oxfmt --migrate keeps prettier's default width, not its own 100
CONVERTED = {**PRETTIER, "printWidth": 80}

# each line differs under semi, tabWidth, quotes, trailingComma or printWidth at 80, 105 and 120
PROBE_TSX = """\
const short = { alpha: "a", beta: 'b' };
function f() { return [1, 2, 3].map((value) => value * 2).filter((value) => value > 2); }
const ninety = callSomething(argumentNumberOne, argumentNumberTwo, argumentNumberThree);
const hundredTen = callSomething(argumentNumberOne, argumentNumberTwo, argumentNumberThree, four);
const items = { first: "the first value in this object", second: "the second value", third: 3 };
"""
PROBE_MD = (
    "# Probe\n\nA paragraph of prose that runs on well past eighty columns, so that a proseWrap "
    "setting of always wraps it and the default keeps it on one line.\n"
)
PROBES = {"probe.tsx": PROBE_TSX, "probe.md": PROBE_MD}

TEMPLATE_SHAPED = """\
export default {
    semi: false,
    tabWidth: 4,
    trailingComma: "es5",
    printWidth: 105,
    ignorePatterns: [],
}
"""


def ts_config(settings: dict[str, Any]) -> str:
    return f"export default {json.dumps(settings, indent=4)}\n"


class Off(BaseSpace):
    pass


class On(BaseSpace):
    bake_manage_content = True

    def _get_managed_files(self) -> dict[str, ManagedFile]:
        # oxfmt.config.ts alone: the .gitignore template would fetch from the network
        return {"oxfmt.config.ts": super()._get_managed_files()["oxfmt.config.ts"]}


class OnWithoutOxfmtConfig(On):
    def _get_managed_files(self) -> dict[str, ManagedFile]:
        return {}


@pytest.fixture(scope="module")
def oxfmt() -> str:
    # fails rather than skips, so these never stop running unnoticed
    path = shutil.which("oxfmt")
    assert path is not None, "oxfmt is not on PATH: run `mise install` (npm:oxfmt in .mise.toml)"
    return path


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    root = tmp_path / "repo"
    (root / ".git").mkdir(parents=True)
    return root


def write(folder: Path, files: dict[str, str]) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    for name, content in files.items():
        (folder / name).write_text(content, encoding="utf-8")


def listing(folder: Path) -> list[str]:
    return sorted(p.name for p in folder.iterdir() if p.is_file())


def apply(
    space: BaseSpace,
    folder: Path,
    monkeypatch: pytest.MonkeyPatch,
    *,
    include: list[str] = MIGRATIONS,
    dry_run: bool = False,
    update: bool = False,
) -> int:
    # bakelib reads the project from the process cwd, which context(chdir=) does not change
    monkeypatch.chdir(folder)
    ctx = context(chdir=folder, dry_run=dry_run)
    try:
        with ctx:
            if update:
                space.update(no_tiers=True, include=include)
            else:
                space.setup_dev(no_tiers=True, include=include)
    except typer.Exit as e:
        return int(e.exit_code)
    return 0


def oxfmt_run(oxfmt: str, folder: Path, *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [oxfmt, *args], cwd=folder, capture_output=True, text=True, encoding="utf-8", check=False
    )


def formatted(oxfmt: str, folder: Path, *config_args: str) -> dict[str, str]:
    write(folder, PROBES)
    try:
        result = oxfmt_run(oxfmt, folder, *config_args, *PROBES)
        assert result.returncode == 0, f"oxfmt in {folder} failed:\n{result.stdout}{result.stderr}"
        return {name: (folder / name).read_text(encoding="utf-8") for name in PROBES}
    finally:
        for name in PROBES:
            (folder / name).unlink()


def assert_formats_like(oxfmt: str, folder: Path, settings: dict[str, Any], tmp_path: Path) -> None:
    # oxfmt finds the config on its own, as `bake lint` runs it, and must match the intended one
    reference = tmp_path / "reference"
    write(reference, {"reference.json": json.dumps(settings)})
    expected = formatted(oxfmt, reference, "-c", "reference.json")
    assert formatted(oxfmt, folder) == expected


def assert_settled(space: BaseSpace, folder: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.chdir(folder)
    ctx = context(chdir=folder, dry_run=True)
    with ctx:
        pending = [key for key, m in space.collect_migrations().items() if m.check(ctx)]
        assert pending == []
        # what `bake lint` reports must agree
        space.lint(no_tiers=True, include=["pending-migrations"])


def assert_no_lint_diff(oxfmt: str, folder: Path, before: str | None) -> None:
    # a config bake wrote or changed must come out as `bake lint` formats it
    config = folder / "oxfmt.config.ts"
    if config.is_file() and config.read_text(encoding="utf-8") != before:
        args = ("--check", "--no-error-on-unmatched-pattern", "oxfmt.config.ts")
        result = oxfmt_run(oxfmt, folder, *args)
        assert result.returncode == 0, result.stdout + result.stderr


@dataclass
class Case:
    space: type[BaseSpace]
    root: dict[str, str]
    # files of the nested folder the case runs in; None runs it at the repo root
    sub: dict[str, str] | None = None
    include: list[str] = field(default_factory=lambda: MIGRATIONS)
    root_after: list[str] | None = None
    sub_after: list[str] | None = None
    # the settings oxfmt should apply where the case runs; None skips the check
    settings: dict[str, Any] | None = None
    fails_with: str | None = None
    outside: dict[str, str] = field(default_factory=dict)


PRETTIERRC = {".prettierrc.json": json.dumps(PRETTIER)}
CONVERTED_FILES = [".prettierrc.json", "oxfmt.config.ts"]

CASES = {
    # managed content off: what the prettier config looks like
    "off, .prettierrc.json": Case(Off, PRETTIERRC, root_after=CONVERTED_FILES, settings=CONVERTED),
    "off, extensionless JSON .prettierrc": Case(
        Off,
        {".prettierrc": json.dumps(PRETTIER)},
        root_after=[".prettierrc", "oxfmt.config.ts"],
        settings=CONVERTED,
    ),
    "off, .prettierrc.json with a BOM": Case(
        Off,
        {".prettierrc.json": "﻿" + json.dumps(PRETTIER)},
        root_after=CONVERTED_FILES,
        settings=CONVERTED,
    ),
    "off, extensionless .prettierrc with a BOM": Case(
        Off,
        {".prettierrc": "\ufeff" + json.dumps(PRETTIER)},
        root_after=[".prettierrc", "oxfmt.config.ts"],
        settings=CONVERTED,
    ),
    "off, prettier.config.mjs": Case(
        Off,
        {"prettier.config.mjs": f"export default {json.dumps(PRETTIER)}\n"},
        root_after=["oxfmt.config.ts", "prettier.config.mjs"],
        settings=CONVERTED,
    ),
    "off, .prettierrc.cjs": Case(
        Off,
        {".prettierrc.cjs": f"module.exports = {json.dumps(PRETTIER)}\n"},
        root_after=[".prettierrc.cjs", "oxfmt.config.ts"],
        settings=CONVERTED,
    ),
    "off, prettier.config.ts": Case(
        Off,
        {"prettier.config.ts": f"export default {json.dumps(PRETTIER)}\n"},
        root_after=["oxfmt.config.ts", "prettier.config.ts"],
        settings=CONVERTED,
    ),
    "off, .prettierrc.yaml stops with a hint": Case(
        Off,
        {".prettierrc.yaml": "semi: false\n"},
        root_after=[".prettierrc.yaml"],
        fails_with="convert it to .prettierrc.json",
    ),
    "off, .prettierignore excludes the new config": Case(
        Off,
        {**PRETTIERRC, ".prettierignore": "*.ts\n"},
        root_after=[".prettierignore", *CONVERTED_FILES],
        settings=CONVERTED,
    ),
    "off, plugins and overrides": Case(
        Off,
        {
            ".prettierrc.json": json.dumps(
                {
                    "semi": False,
                    "plugins": ["prettier-plugin-organize-imports"],
                    "overrides": [{"files": "*.md", "options": {"proseWrap": "always"}}],
                }
            )
        },
        root_after=CONVERTED_FILES,
        settings={
            "semi": False,
            "printWidth": 80,
            "overrides": [{"files": ["*.md"], "options": {"proseWrap": "always"}}],
        },
    ),
    "off, a shared config oxfmt cannot load": Case(
        Off,
        {".prettierrc.json": '"@company/prettier-config"\n'},
        root_after=[".prettierrc.json"],
        fails_with="oxfmt --migrate=prettier",
    ),
    # managed content off: where the configs live
    "off, oxfmt.config.ts beside it": Case(
        Off,
        {**PRETTIERRC, "oxfmt.config.ts": ts_config(ROOT)},
        root_after=CONVERTED_FILES,
        settings=ROOT,
    ),
    "off, a hand .oxfmtrc.json beside it": Case(
        Off,
        {**PRETTIERRC, ".oxfmtrc.json": json.dumps(ROOT)},
        root_after=[".oxfmtrc.json", ".prettierrc.json"],
        settings=ROOT,
    ),
    "off, a nested folder under the root's config": Case(
        Off,
        {"oxfmt.config.ts": ts_config(ROOT)},
        sub=PRETTIERRC,
        sub_after=[".prettierrc.json"],
        settings=ROOT,
    ),
    "off, a config above the git root does not count": Case(
        Off,
        PRETTIERRC,
        outside={"oxfmt.config.ts": ts_config(ROOT)},
        root_after=CONVERTED_FILES,
        settings=CONVERTED,
    ),
    # managed content on
    "on, the managed config replaces every other": Case(
        On,
        {
            **PRETTIERRC,
            ".oxfmtrc.json": json.dumps(ROOT),
            "oxfmt.config.mjs": ts_config(ROOT),
            ".prettierignore": "dist/\n",
        },
        include=WITH_SYNC,
        root_after=[".prettierignore", "bake.lock", "oxfmt.config.ts"],
        settings=MANAGED,
    ),
    "on, a hand config in the template's shape is taken over": Case(
        On,
        {"oxfmt.config.ts": TEMPLATE_SHAPED},
        include=WITH_SYNC,
        root_after=["bake.lock", "oxfmt.config.ts"],
        settings=MANAGED,
    ),
    "on, any other hand config stops sync": Case(
        On,
        {"oxfmt.config.ts": ts_config(ROOT)},
        include=WITH_SYNC,
        root_after=["oxfmt.config.ts"],
        fails_with="bake mc sync --force",
    ),
    "on, without a managed oxfmt.config.ts the hand one stays": Case(
        OnWithoutOxfmtConfig,
        {**PRETTIERRC, "oxfmt.config.ts": ts_config(ROOT)},
        root_after=CONVERTED_FILES,
        settings=ROOT,
    ),
    "on, without a managed oxfmt.config.ts a prettier config is converted": Case(
        OnWithoutOxfmtConfig, PRETTIERRC, root_after=CONVERTED_FILES, settings=CONVERTED
    ),
    "on, a nested folder's configs shadowing the root's are removed": Case(
        On,
        {"oxfmt.config.ts": ts_config(ROOT)},
        sub={**PRETTIERRC, "oxfmt.config.ts": ts_config(PRETTIER), ".oxfmtrc.json": "{}"},
        sub_after=[],
        settings=ROOT,
    ),
    "on, a nested folder nothing covers is converted": Case(
        On, {}, sub=PRETTIERRC, sub_after=CONVERTED_FILES, settings=CONVERTED
    ),
    "on at the root, a nested folder with it off": Case(
        Off,
        {"oxfmt.config.ts": TEMPLATE_SHAPED},
        sub=PRETTIERRC,
        sub_after=[".prettierrc.json"],
        settings=MANAGED,
    ),
}


@pytest.mark.parametrize("case", list(CASES.values()), ids=list(CASES))
def test_migrations_leave_the_expected_files_and_settings(
    case: Case,
    oxfmt: str,
    repo: Path,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture,
) -> None:
    write(tmp_path, case.outside)
    write(repo, case.root)
    folder = repo if case.sub is None else repo / "svc"
    write(folder, case.sub or {})
    before = (
        (folder / "oxfmt.config.ts").read_text(encoding="utf-8")
        if (folder / "oxfmt.config.ts").is_file()
        else None
    )

    exit_code = apply(case.space(), folder, monkeypatch, include=case.include)

    err = strip_ansi(capsys.readouterr().err)
    if case.fails_with is not None:
        assert exit_code != 0
        assert case.fails_with in err
    else:
        assert exit_code == 0, err
    if case.root_after is not None:
        assert listing(repo) == case.root_after
    if case.sub_after is not None:
        assert listing(folder) == case.sub_after
    if case.fails_with is not None:
        return
    if case.settings is not None:
        assert_formats_like(oxfmt, folder, case.settings, tmp_path)
    assert_no_lint_diff(oxfmt, folder, before)
    assert_settled(case.space(), folder, monkeypatch)


def test_the_converted_config_is_plain_typescript(
    oxfmt: str, repo: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _ = oxfmt
    write(repo, PRETTIERRC)

    assert apply(Off(), repo, monkeypatch) == 0

    config = (repo / "oxfmt.config.ts").read_text(encoding="utf-8")
    assert config.startswith("export default {\n")
    # formatted with its own settings: keys unquoted, no semicolon
    assert "    semi: false," in config
    assert config.rstrip().endswith("}")


def test_dry_run_changes_nothing(
    oxfmt: str, repo: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture
) -> None:
    _ = oxfmt
    write(repo, PRETTIERRC)

    assert apply(Off(), repo, monkeypatch, dry_run=True) == 0

    assert listing(repo) == [".prettierrc.json"]
    assert "oxfmt --migrate=prettier" in capsys.readouterr().err


def test_switching_a_repo_with_nested_bakebooks_to_managed_content(
    oxfmt: str, repo: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # off: no root config, so the nested folder converts its own prettier config
    write(repo / "svc", PRETTIERRC)
    assert apply(Off(), repo / "svc", monkeypatch) == 0
    assert listing(repo / "svc") == CONVERTED_FILES

    # on at the root: the managed config is written there
    assert apply(On(), repo, monkeypatch, include=WITH_SYNC) == 0
    # on in the nested folder: its own config would shadow the root's, so it goes
    assert apply(On(), repo / "svc", monkeypatch) == 0

    assert listing(repo / "svc") == []
    assert_formats_like(oxfmt, repo / "svc", MANAGED, tmp_path)
    assert_settled(On(), repo / "svc", monkeypatch)


def test_switching_a_converted_root_to_managed_content_needs_one_forced_sync(
    oxfmt: str, repo: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    write(repo, PRETTIERRC)
    assert apply(Off(), repo, monkeypatch) == 0

    # the converted file is a hand oxfmt.config.ts, which sync never overwrites unasked
    assert apply(On(), repo, monkeypatch, include=WITH_SYNC) != 0
    monkeypatch.chdir(repo)
    ctx = context(chdir=repo, dry_run=False)
    with ctx:
        On().managed_content_sync(force=True)
    assert apply(On(), repo, monkeypatch, include=WITH_SYNC) == 0

    assert listing(repo) == ["bake.lock", "oxfmt.config.ts"]
    assert_formats_like(oxfmt, repo, MANAGED, tmp_path)


def test_a_nested_folder_without_a_bakefile_keeps_its_config(
    oxfmt: str, repo: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # only a bakebook's own folder is migrated; a nested config is the repo's choice
    write(repo / "docs", {".oxfmtrc.json": json.dumps(ROOT)})

    assert apply(On(), repo, monkeypatch, include=WITH_SYNC) == 0

    assert listing(repo / "docs") == [".oxfmtrc.json"]
    assert oxfmt_run(oxfmt, repo, "--check", ".").returncode in (0, 1)


# end to end: a real `bake` process, as a user and `bake foreach` run it

ON_BAKEFILE = """
from bakelib import BaseSpace


class Book(BaseSpace):
    bake_manage_content = True

    def _get_managed_files(self):
        return {"oxfmt.config.ts": super()._get_managed_files()["oxfmt.config.ts"]}


bakebook = Book()
"""
OFF_BAKEFILE = """
from bakelib import BaseSpace

bakebook = BaseSpace()
"""
META_BAKEFILE = """
from bakelib import ForeachCommand, MetaBakebook

bakebook = MetaBakebook(
    sub_bakebooks=["a", "b"], foreach_commands={"setup-dev": ForeachCommand()}
)
"""


@pytest.fixture
def real_bake(isolate_virtual_env: None) -> Iterator[None]:
    _ = isolate_virtual_env
    yield


def bake(folder: Path, *args: str) -> subprocess.CompletedProcess[str]:
    return run(["bake", *args], cwd=folder, check=False, capture_output=True)


def test_bake_setup_dev_in_a_nested_folder_under_the_root_config(
    oxfmt: str, real_bake: None, repo: Path, tmp_path: Path
) -> None:
    _ = real_bake
    write(repo, {"oxfmt.config.ts": ts_config(ROOT)})
    write(repo / "svc", {**PRETTIERRC, "bakefile.py": textwrap.dedent(OFF_BAKEFILE)})

    result = bake(repo / "svc", "setup-dev", "--no-tiers", "--include", "apply-migrations")

    assert result.returncode == 0, result.stdout + result.stderr
    assert not (repo / "svc" / "oxfmt.config.ts").exists()
    assert not (repo / "svc" / ".oxfmtrc.json").exists()
    assert_formats_like(oxfmt, repo / "svc", ROOT, tmp_path)


def test_bake_setup_dev_switching_the_root_to_managed_content(
    oxfmt: str, real_bake: None, repo: Path, tmp_path: Path
) -> None:
    _ = real_bake
    write(repo, {**PRETTIERRC, "bakefile.py": textwrap.dedent(ON_BAKEFILE)})

    args = ("--no-tiers", "--include", "apply-migrations", "--include", "managed-content-sync")
    result = bake(repo, "setup-dev", *args)

    assert result.returncode == 0, result.stdout + result.stderr
    assert not (repo / ".prettierrc.json").exists()
    assert_formats_like(oxfmt, repo, MANAGED, tmp_path)


def test_bake_update_applies_them_too(
    oxfmt: str, real_bake: None, repo: Path, tmp_path: Path
) -> None:
    _ = real_bake
    write(repo, {**PRETTIERRC, "bakefile.py": textwrap.dedent(OFF_BAKEFILE)})

    result = bake(repo, "update", "--no-tiers", "--include", "apply-migrations")

    assert result.returncode == 0, result.stdout + result.stderr
    assert listing(repo) == sorted(["bakefile.py", *CONVERTED_FILES])
    assert_formats_like(oxfmt, repo, CONVERTED, tmp_path)


def test_bake_foreach_setup_dev_across_nested_bakebooks(
    oxfmt: str, real_bake: None, repo: Path, tmp_path: Path
) -> None:
    _ = real_bake
    write(repo, {"bakefile.py": textwrap.dedent(META_BAKEFILE)})
    for name in ("a", "b"):
        write(repo / name, {**PRETTIERRC, "bakefile.py": textwrap.dedent(OFF_BAKEFILE)})

    # nothing covers the nested folders yet, so each converts its own
    result = bake(repo, "foreach", "setup-dev", "--no-tiers", "--include", "apply-migrations")
    assert result.returncode == 0, result.stdout + result.stderr
    for name in ("a", "b"):
        assert listing(repo / name) == sorted(["bakefile.py", *CONVERTED_FILES])
        assert_formats_like(oxfmt, repo / name, CONVERTED, tmp_path)

    # with a root config instead, a fresh nested folder converts nothing
    write(repo, {"oxfmt.config.ts": ts_config(ROOT)})
    write(repo / "c", {**PRETTIERRC, "bakefile.py": textwrap.dedent(OFF_BAKEFILE)})
    meta = META_BAKEFILE.replace('["a", "b"]', '["c"]')
    write(repo, {"bakefile.py": textwrap.dedent(meta)})
    result = bake(repo, "foreach", "setup-dev", "--no-tiers", "--include", "apply-migrations")
    assert result.returncode == 0, result.stdout + result.stderr
    assert listing(repo / "c") == [".prettierrc.json", "bakefile.py"]
    assert_formats_like(oxfmt, repo / "c", ROOT, tmp_path)
