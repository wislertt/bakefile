import re
import shutil
import subprocess
from pathlib import Path

import pytest

from bakelib.spaces import github_actions
from bakelib.spaces.github_actions import bump_action_pins

OLD_SHA = "a" * 40
NEW_SHA = "b" * 40
OTHER_SHA = "c" * 40


class FakeActionsUp:
    def __init__(self, bumps: dict[str, str]):
        self.bumps = bumps
        self.calls: list[list[str]] = []
        self.workflows: list[str] = []

    def __call__(self, args: list[str], **_kwargs) -> subprocess.CompletedProcess:
        self.calls.append(args)
        directory = Path(args[args.index("--dir") + 1])
        for workflow in directory.rglob("*.yml"):
            text = workflow.read_text()
            self.workflows.append(text)
            for old, new in self.bumps.items():
                text = text.replace(old, new)
            workflow.write_text(text)
        return subprocess.CompletedProcess(args, 0)


@pytest.fixture
def actions_up(monkeypatch):
    fake = FakeActionsUp(
        {f"actions/checkout@{OLD_SHA} # v1.0.0": f"actions/checkout@{NEW_SHA} # v1.1.0"}
    )
    monkeypatch.setattr("bakelib.spaces.github_actions.action_pins.subprocess.run", fake)
    return fake


@pytest.mark.usefixtures("actions_up")
def test_bumps_pin_in_yml_template(tmp_path):
    template = tmp_path / "ci.yml"
    template.write_text(
        "jobs:\n"
        "    check:\n"
        "        # (editable) steps\n"
        "{% editable steps %}\n"
        "        steps:\n"
        f"            - uses: actions/checkout@{OLD_SHA} # v1.0.0\n"
        "{% endeditable %}\n"
    )

    changed = bump_action_pins([template], min_age_days=3)

    assert changed == [template]
    assert template.read_text() == (
        "jobs:\n"
        "    check:\n"
        "        # (editable) steps\n"
        "{% editable steps %}\n"
        "        steps:\n"
        f"            - uses: actions/checkout@{NEW_SHA} # v1.1.0\n"
        "{% endeditable %}\n"
    )


@pytest.mark.usefixtures("actions_up")
def test_bumps_pin_in_python_string_and_keeps_other_text(tmp_path):
    module = tmp_path / "inserts.py"
    module.write_text(
        'CHILD_JOB = """\\\n'
        "audit:\n"
        "    steps:\n"
        f"        - uses: actions/checkout@{OLD_SHA} # v1.0.0\n"
        f"        - uses: other/action@{OTHER_SHA} # v2.0.0\n"
        '"""\n'
    )

    bump_action_pins([module], min_age_days=3)

    assert module.read_text() == (
        'CHILD_JOB = """\\\n'
        "audit:\n"
        "    steps:\n"
        f"        - uses: actions/checkout@{NEW_SHA} # v1.1.0\n"
        f"        - uses: other/action@{OTHER_SHA} # v2.0.0\n"
        '"""\n'
    )


def test_keeps_inline_editable_tags_around_pin(tmp_path, actions_up):
    template = tmp_path / "security.yml"
    template.write_text(
        "              uses: actions/checkout@{% editable checkout_pin %}"
        f"{OLD_SHA} # v1.0.0{{% endeditable %}}\n"
    )

    bump_action_pins([template], min_age_days=3)

    assert template.read_text() == (
        "              uses: actions/checkout@{% editable checkout_pin %}"
        f"{NEW_SHA} # v1.1.0{{% endeditable %}}\n"
    )
    assert f"- uses: actions/checkout@{OLD_SHA} # v1.0.0\n" in actions_up.workflows[0]


def test_each_unique_pin_is_one_step_and_runs_with_min_age(tmp_path, actions_up):
    pin = f"actions/checkout@{OLD_SHA} # v1.0.0"
    first, second = tmp_path / "a.yml", tmp_path / "b.py"
    first.write_text(f"uses: {pin}\nuses: {pin}\n")
    second.write_text(f"X = 'uses: {pin}'\n")

    bump_action_pins([first, second], min_age_days=3)

    assert len(actions_up.calls) == 1
    assert actions_up.calls[0][-2:] == ["--min-age", "3"]
    assert actions_up.workflows[0].count("uses:") == 1


@pytest.mark.usefixtures("actions_up")
def test_unchanged_files_are_not_rewritten(tmp_path):
    bumped, kept = tmp_path / "a.yml", tmp_path / "b.yml"
    bumped.write_text(f"uses: actions/checkout@{OLD_SHA} # v1.0.0\n")
    kept.write_text(f"uses: other/action@{OTHER_SHA} # v2.0.0\n")
    kept_mtime = kept.stat().st_mtime_ns

    changed = bump_action_pins([bumped, kept], min_age_days=3)

    assert changed == [bumped]
    assert kept.stat().st_mtime_ns == kept_mtime


def test_no_pins_means_no_actions_up_run(tmp_path, actions_up):
    template = tmp_path / "plain.yml"
    template.write_text("name: plain\n")

    assert bump_action_pins([template], min_age_days=3) == []
    assert actions_up.calls == []


def test_a_bare_tag_and_a_local_path_are_left_as_they_are(tmp_path, actions_up):
    text = (
        "lint:\n"
        "    uses: company/workflows/.github/workflows/lint.yml@v1\n"
        "test:\n"
        "    uses: ./.github/workflows/test.yml\n"
        "build:\n"
        "    steps:\n"
        "        - uses: actions/checkout@v4 # v4\n"
        "        - uses: ./local/action\n"
    )
    source = tmp_path / "jobs.yml"
    source.write_text(text)

    assert bump_action_pins([source], min_age_days=3) == []
    assert source.read_text() == text
    assert actions_up.calls == []


@pytest.mark.usefixtures("actions_up")
def test_a_folder_is_searched_for_yaml_and_python_files(tmp_path):
    pin = f"uses: actions/checkout@{OLD_SHA} # v1.0.0\n"
    bumped = f"uses: actions/checkout@{NEW_SHA} # v1.1.0\n"
    folder = tmp_path / "jobs"
    (folder / "deep").mkdir(parents=True)
    sources = [folder / "a.yml", folder / "b.yaml", folder / "deep" / "c.py"]
    other = folder / "notes.md"
    for path in [*sources, other]:
        path.write_text(pin)

    changed = bump_action_pins([folder], min_age_days=3)

    assert changed == sources
    assert [path.read_text() for path in sources] == [bumped] * 3
    assert other.read_text() == pin


@pytest.mark.usefixtures("actions_up")
def test_a_listed_file_is_bumped_whatever_its_suffix(tmp_path):
    source = tmp_path / "jobs.txt"
    source.write_text(f"uses: actions/checkout@{OLD_SHA} # v1.0.0\n")

    assert bump_action_pins([source], min_age_days=3) == [source]


SHIPPED = Path(github_actions.__file__).parent
ANY_SHA = re.compile(r"@(\{% editable \w+ %\})?[0-9a-f]{40} ")


def test_every_pin_bakelib_ships_is_bumped(tmp_path, monkeypatch):
    def bump_all(args: list[str], **_kwargs) -> subprocess.CompletedProcess:
        workflow = next(Path(args[args.index("--dir") + 1]).rglob("*.yml"))
        workflow.write_text(ANY_SHA.sub(f"@{NEW_SHA} ", workflow.read_text()))
        return subprocess.CompletedProcess(args, 0)

    monkeypatch.setattr("bakelib.spaces.github_actions.action_pins.subprocess.run", bump_all)
    copy = tmp_path / "github_actions"
    shutil.copytree(SHIPPED, copy, ignore=shutil.ignore_patterns("__pycache__"))

    bump_action_pins([copy], min_age_days=3)

    pins = [m for path in copy.rglob("*.yml") for m in ANY_SHA.finditer(path.read_text())]
    assert len(pins) > 10
    assert all(NEW_SHA in m[0] for m in pins)


@pytest.mark.parametrize("quote", ['"', "'"])
def test_a_quoted_pin_is_bumped_and_keeps_its_quotes(tmp_path, actions_up, quote):
    source = tmp_path / "jobs.yml"
    source.write_text(
        f"- uses: {quote}actions/checkout@{OLD_SHA}{quote} # v1.0.0\n"
        f"- uses: {quote}actions/checkout@{{% editable pin %}}{OLD_SHA}{quote} # v1.0.0"
        "{% endeditable %}\n"
    )

    bump_action_pins([source], min_age_days=3)

    assert source.read_text() == (
        f"- uses: {quote}actions/checkout@{NEW_SHA}{quote} # v1.1.0\n"
        f"- uses: {quote}actions/checkout@{{% editable pin %}}{NEW_SHA}{quote} # v1.1.0"
        "{% endeditable %}\n"
    )
    assert f"- uses: actions/checkout@{OLD_SHA} # v1.0.0\n" in actions_up.workflows[0]


def test_a_pin_actions_up_drops_from_the_workflow_fails_and_keeps_the_files(tmp_path, monkeypatch):
    fake = FakeActionsUp({f"actions/checkout@{OLD_SHA} # v1.0.0": "actions/checkout@v1"})
    monkeypatch.setattr("bakelib.spaces.github_actions.action_pins.subprocess.run", fake)
    text = f"steps:\n    - uses: actions/checkout@{OLD_SHA} # v1.0.0\n"
    template = tmp_path / "ci.yml"
    template.write_text(text)

    with pytest.raises(RuntimeError, match="actions-up left 0 pins in the workflow, expected 1"):
        bump_action_pins([template], min_age_days=3)

    assert template.read_text() == text
