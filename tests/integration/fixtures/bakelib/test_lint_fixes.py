import subprocess
from pathlib import Path

import pytest
import typer

from bake import context
from bake.ui.logger import strip_ansi
from bake.ui.look import MARKS
from bakelib import BaseSpace, PythonSpace, RustSpace

PYPROJECT = '[project]\nname = "probe"\nversion = "0"\n'
CARGO_TOML = '[package]\nname = "probe"\nversion = "0.1.0"\nedition = "2021"\n'
UNUSED_IMPORT = "import os\nimport sys\n\nx = sys.path\n"
UNUSED_IMPORT_FIXED = "import sys\n\nx = sys.path\n"
RUN_AGAIN = "If files changed, run `bake lint` again."
BY_HAND = "Fix by hand what the tool could not fix."


def _write(folder: Path, files: dict[str, str]) -> None:
    for name, text in files.items():
        (folder / name).parent.mkdir(parents=True, exist_ok=True)
        (folder / name).write_text(text, encoding="utf-8", newline="\n")


def _lint(space: BaseSpace, *steps: str) -> int:
    try:
        with context(chdir=Path.cwd()):
            space.lint(no_tiers=True, include=list(steps))
    except typer.Exit as e:
        return int(e.exit_code)
    return 0


def _assert_fails_with_the_fix_then_passes(
    space: BaseSpace, step: str, file: Path, fixed: str, capfd: pytest.CaptureFixture
) -> None:
    first = _lint(space, step)
    captured = capfd.readouterr()
    output = strip_ansi(captured.out + captured.err)

    assert first == 1, output
    assert RUN_AGAIN in output
    assert file.name in output
    assert file.read_text(encoding="utf-8") == fixed

    second = _lint(space, step)
    captured = capfd.readouterr()
    output = strip_ansi(captured.out + captured.err)

    assert second == 0, output
    assert RUN_AGAIN not in output
    assert file.read_text(encoding="utf-8") == fixed


@pytest.fixture
def project(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.chdir(tmp_path)
    # uv or oxfmt may be a mise shim, which refuses to start beside an untrusted mise.toml
    monkeypatch.setenv("MISE_TRUSTED_CONFIG_PATHS", str(tmp_path))
    return tmp_path


@pytest.mark.parametrize(
    ("space", "step", "name", "text", "fixed"),
    [
        pytest.param(BaseSpace, "oxfmt", "a.json", '{"a":1}', '{ "a": 1 }\n', id="oxfmt"),
        pytest.param(
            BaseSpace,
            "toml-sort-mise",
            "mise.toml",
            '[env]\nB = "1"\nA = "2"\n',
            '[env]\nA = "2"\nB = "1"\n',
            id="toml-sort-mise",
        ),
        pytest.param(
            PythonSpace,
            "toml-sort-pyproject",
            "pyproject.toml",
            f"[tool.b]\nx = 1\n\n[tool.a]\nx = 1\n\n{PYPROJECT}",
            f"{PYPROJECT}\n[tool.a]\nx = 1\n\n[tool.b]\nx = 1\n",
            id="toml-sort-pyproject",
        ),
        pytest.param(PythonSpace, "ruff-format", "a.py", "x=1\n", "x = 1\n", id="ruff-format"),
        pytest.param(
            PythonSpace, "ruff-check", "a.py", UNUSED_IMPORT, UNUSED_IMPORT_FIXED, id="ruff-check"
        ),
    ],
)
def test_a_file_needing_a_fix_fails_lint_and_the_next_run_passes(
    space: type[BaseSpace],
    step: str,
    name: str,
    text: str,
    fixed: str,
    project: Path,
    capfd: pytest.CaptureFixture,
) -> None:
    _write(project, {"pyproject.toml": PYPROJECT, name: text})

    _assert_fails_with_the_fix_then_passes(space(), step, project / name, fixed, capfd)


def test_a_fix_command_that_fails_still_says_what_to_do(
    project: Path, capfd: pytest.CaptureFixture
) -> None:
    _write(project, {"a.json": '{"a":1}', "broken.json": '{"a": '})

    code = _lint(BaseSpace(), "oxfmt")
    captured = capfd.readouterr()
    output = strip_ansi(captured.out + captured.err)

    assert code != 0, output
    assert "broken.json" in output
    assert RUN_AGAIN in output
    assert BY_HAND in output
    assert (project / "a.json").read_text(encoding="utf-8") == '{ "a": 1 }\n'


def test_a_stale_uv_lock_fails_lint_once_and_the_later_steps_still_report(
    project: Path, capfd: pytest.CaptureFixture, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("UV_OFFLINE", "1")
    steps = ["uv-lock", "toml-sort-pyproject"]
    package = "[tool.uv]\npackage = false\n"
    _write(project, {"pyproject.toml": PYPROJECT, "dep/pyproject.toml": f"{PYPROJECT}\n{package}"})
    subprocess.run(["uv", "lock"], check=True)
    assert _lint(PythonSpace(), *steps) == 0
    dependency = 'dependencies = ["dep"]\n\n[tool.uv.sources]\ndep = { path = "dep" }\n'
    _write(
        project,
        {
            "pyproject.toml": f"[tool.a]\nx = 1\n\n{PYPROJECT}{dependency}",
            "dep/pyproject.toml": f"{PYPROJECT}\n{package}".replace("probe", "dep"),
        },
    )
    capfd.readouterr()

    first = _lint(PythonSpace(), *steps)
    captured = capfd.readouterr()
    output = " ".join(strip_ansi(captured.out + captured.err).split())

    assert first == 1, output
    assert "The lockfile at `uv.lock` needs to be updated" in output
    assert all(f"{MARKS.fail} {step} exit 1" in output for step in steps), output
    assert 'name = "dep"' in (project / "uv.lock").read_text(encoding="utf-8")
    assert _lint(PythonSpace(), *steps) == 0


@pytest.mark.parametrize("setting", ["fix", "fix-only"])
def test_ruff_check_fails_on_a_fix_when_the_project_turns_fixing_on(
    setting: str, project: Path, capfd: pytest.CaptureFixture
) -> None:
    config = f"{PYPROJECT}\n[tool.ruff]\n{setting} = true\n"
    _write(project, {"pyproject.toml": config, "a.py": UNUSED_IMPORT})

    _assert_fails_with_the_fix_then_passes(
        PythonSpace(), "ruff-check", project / "a.py", UNUSED_IMPORT_FIXED, capfd
    )


@pytest.mark.parametrize(
    ("step", "tool", "name", "text", "fixed"),
    [
        pytest.param(
            "cargo-sort",
            "cargo sort",
            "Cargo.toml",
            f'{CARGO_TOML}\n[dependencies]\nb = "1"\na = "1"\n',
            f'{CARGO_TOML}\n[dependencies]\na = "1"\nb = "1"\n',
            id="cargo-sort-order",
        ),
        pytest.param(
            "cargo-sort",
            "cargo sort",
            "Cargo.toml",
            CARGO_TOML.replace("name = ", "name="),
            CARGO_TOML,
            id="cargo-sort-format",
        ),
        pytest.param(
            "cargo-fmt",
            "cargo +nightly fmt",
            "src/lib.rs",
            "pub fn f( ) { }\n",
            "pub fn f() {}\n",
            id="cargo-fmt",
        ),
    ],
)
def test_a_rust_file_needing_a_fix_fails_lint_and_the_next_run_passes(
    step: str,
    tool: str,
    name: str,
    text: str,
    fixed: str,
    project: Path,
    capfd: pytest.CaptureFixture,
) -> None:
    if subprocess.run(f"{tool} --version", shell=True, capture_output=True).returncode:
        pytest.skip(f"{tool} is not installed")
    _write(project, {"Cargo.toml": CARGO_TOML, "src/lib.rs": "", name: text})

    _assert_fails_with_the_fix_then_passes(RustSpace(), step, project / name, fixed, capfd)
