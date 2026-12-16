import re
import subprocess
import tempfile
from collections.abc import Callable, Iterable
from pathlib import Path

# the part of a `uses:` before its `@`: owner, repository and an optional path in it
ACTION = r"(?P<owner>[\w.-]+)/(?P<repo>[\w.-]+)(?:/[\w./-]*)?"
# a quoted call closes its quote between the SHA and the tag comment
_PIN = re.compile(
    rf"(?P<action>{ACTION})@(?P<open>\{{% editable \w+ %\}})?"
    r"""(?P<sha>[0-9a-f]{40})(?P<quote>["']?) # (?P<tag>[\w.+-]+)"""
)
SOURCE_SUFFIXES = {".yml", ".yaml", ".py"}


def _unquoted_pin(match: re.Match[str]) -> str:
    return f"{match['action']}@{match['sha']} # {match['tag']}"


def _bumped_as_written(match: re.Match[str], new_pins: dict[str, str]) -> str:
    action, rest = new_pins[_unquoted_pin(match)].split("@", 1)
    sha, tag = rest.split(" # ", 1)
    return f"{action}@{match['open'] or ''}{sha}{match['quote']} # {tag}"


def _scratch_workflow(pins: list[str]) -> str:
    steps = "".join(f"            - uses: {pin}\n" for pin in pins)
    return f"on: push\njobs:\n    bump:\n        runs-on: ubuntu-latest\n        steps:\n{steps}"


def _source_files(paths: Iterable[Path]) -> list[Path]:
    files: list[Path] = []
    for path in paths:
        if path.is_dir():
            files += sorted(
                p for p in path.rglob("*") if p.suffix in SOURCE_SUFFIXES and p.is_file()
            )
        else:
            files.append(path)
    return list(dict.fromkeys(files))


def _run_actions_up(command: list[str]) -> None:
    subprocess.run(command, check=True)


def bump_action_pins(
    paths: Iterable[Path],
    min_age_days: int,
    run: Callable[[list[str]], object] = _run_actions_up,
) -> list[Path]:
    texts = {path: path.read_text(encoding="utf-8") for path in _source_files(paths)}
    pins = list(
        dict.fromkeys(_unquoted_pin(m) for text in texts.values() for m in _PIN.finditer(text))
    )
    if not pins:
        return []
    with tempfile.TemporaryDirectory() as tmp:
        workflow = Path(tmp) / "pins.yml"
        workflow.write_text(_scratch_workflow(pins), encoding="utf-8")
        run(["actions-up", "--dir", tmp, "-r", "--yes", "--min-age", str(min_age_days)])
        bumped = [_unquoted_pin(m) for m in _PIN.finditer(workflow.read_text(encoding="utf-8"))]
    if len(bumped) != len(pins):
        raise RuntimeError(
            f"actions-up left {len(bumped)} pins in the workflow, expected {len(pins)}"
        )
    new_pins = dict(zip(pins, bumped, strict=True))
    changed = []
    for path, text in texts.items():
        new_text = _PIN.sub(lambda m: _bumped_as_written(m, new_pins), text)
        if new_text != text:
            path.write_text(new_text, encoding="utf-8")
            changed.append(path)
    return changed
