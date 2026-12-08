from pathlib import Path

from bakelib import BaseFactory, LocalMarkdownTrackerFactory
from bakelib.managed_content import ManagedFile
from bakelib.spaces.base import BaseSpace
from tests.utils.design_doc import design_doc_differences, table_under

DESIGN_DOC = Path(__file__).parents[4] / "src" / "bakelib" / "factories" / "README.md"
GLOSSARY_MAP = "GLOSSARY-MAP.md"
SHARED_GLOSSARY = "docs/reference/SHARED-GLOSSARY.md"
STEERING = "docs/agents/steering.md"
CONTENT_TABLE = "Which home for which content"
SMALL_DOC = """\
## Base Factory (`BaseFactory`)

### `NOTES.md`

| Part       | Owner         | Kind      | Filled by                         |
| ---------- | ------------- | --------- | --------------------------------- |
| Opening    | repo          | editable  | block `intro` (planned)           |
| The rest   | repo          | editable  | block `body`                      |
| Rows       | `BaseFactory` | patterned | hook `rows`, from `_get_rows()`   |
| More rows (planned) | `BaseFactory` | patterned | hook `more`, from `_get_more()` |

### `LATER.md` (planned)

| Part       | Owner | Kind     | Filled by    |
| ---------- | ----- | -------- | ------------ |
| Whole file | repo  | editable | block `body` |

### Files the base Factory does not manage

| Path        | Holds                |
| ----------- | -------------------- |
| `README.md` | What the project is  |
"""
NOTES = "# Notes\n\n{% editable body %}\nText.\n{% endeditable %}\n\n{% hook rows %}\n"


class PlainSpace(BaseSpace):
    pass


class FactoryBakebook(LocalMarkdownTrackerFactory, BaseFactory):
    bake_manage_content = True


def _factory_files(bakebook: BaseSpace) -> dict[str, ManagedFile]:
    of_any_space = PlainSpace()._get_managed_files()
    return {
        path: managed_file
        for path, managed_file in bakebook._get_managed_files().items()
        if path not in of_any_space
    }


def _differences(bakebook: BaseSpace) -> list[str]:
    return design_doc_differences(DESIGN_DOC.read_text(encoding="utf-8"), _factory_files(bakebook))


def _renamed(managed_file: ManagedFile, old: str, new: str) -> ManagedFile:
    source = managed_file.read_template()
    assert old in source
    return ManagedFile.from_text(source.replace(old, new))


def test_the_design_doc_names_the_files_blocks_and_hooks_the_factory_declares() -> None:
    assert _differences(FactoryBakebook()) == []


def test_a_renamed_editable_block_is_named_on_both_sides() -> None:
    class Renamed(FactoryBakebook):
        def _get_managed_files(self) -> dict[str, ManagedFile]:
            files = super()._get_managed_files()
            renamed = _renamed(files[GLOSSARY_MAP], "{% editable repo %}", "{% editable own %}")
            return {**files, GLOSSARY_MAP: renamed}

    assert _differences(Renamed()) == [
        "GLOSSARY-MAP.md: Editable block `repo` is in the design doc, not in the code",
        "GLOSSARY-MAP.md: Editable block `own` is in the code, not in the design doc",
    ]


def test_a_renamed_template_hook_is_named_on_both_sides() -> None:
    class Renamed(FactoryBakebook):
        def _get_managed_files(self) -> dict[str, ManagedFile]:
            files = super()._get_managed_files()
            renamed = _renamed(files[SHARED_GLOSSARY], "{% hook topics %}", "{% hook subjects %}")
            return {**files, SHARED_GLOSSARY: renamed}

    assert _differences(Renamed()) == [
        "docs/reference/SHARED-GLOSSARY.md: Template hook `topics` is in the design doc, "
        "not in the code",
        "docs/reference/SHARED-GLOSSARY.md: Template hook `subjects` is in the code, "
        "not in the design doc",
    ]


def test_a_removed_managed_file_is_named() -> None:
    class Removed(FactoryBakebook):
        def _get_managed_files(self) -> dict[str, ManagedFile]:
            files = super()._get_managed_files()
            del files["docs/agents/domain.md"]
            return files

    assert _differences(Removed()) == [
        "docs/agents/domain.md: managed file is in the design doc, not in the code"
    ]


def test_a_managed_file_the_doc_does_not_name_is_reported() -> None:
    files = {"NOTES.md": ManagedFile.from_text(NOTES), "EXTRA.md": ManagedFile.from_text("x\n")}

    assert design_doc_differences(SMALL_DOC, files) == [
        "EXTRA.md: managed file is in the code, not in the design doc"
    ]


def test_a_planned_row_is_not_compared_before_its_code_lands() -> None:
    assert design_doc_differences(SMALL_DOC, {"NOTES.md": ManagedFile.from_text(NOTES)}) == []


def test_a_planned_row_is_not_compared_after_its_code_lands() -> None:
    landed = NOTES + "{% hook more %}\n{% editable intro %}\nText.\n{% endeditable %}\n"

    assert design_doc_differences(SMALL_DOC, {"NOTES.md": ManagedFile.from_text(landed)}) == []


def test_a_planned_file_is_not_compared_after_its_code_lands() -> None:
    files = {
        "NOTES.md": ManagedFile.from_text(NOTES),
        "LATER.md": ManagedFile.from_text("{% editable other %}\nText.\n{% endeditable %}\n"),
    }

    assert design_doc_differences(SMALL_DOC, files) == []


def test_a_row_that_loses_its_planned_mark_is_compared() -> None:
    doc = SMALL_DOC.replace("block `intro` (planned)", "block `intro`")

    assert design_doc_differences(doc, {"NOTES.md": ManagedFile.from_text(NOTES)}) == [
        "NOTES.md: Editable block `intro` is in the design doc, not in the code"
    ]


def test_steering_md_carries_the_content_table_of_the_design_doc() -> None:
    template = FactoryBakebook()._get_managed_files()[STEERING].read_template()

    in_doc = table_under(DESIGN_DOC.read_text(encoding="utf-8"), f"### {CONTENT_TABLE}")
    assert in_doc[0] == ["Content", "Home"]
    assert ["Why a decision was made", "an ADR in `docs/adr/`"] in in_doc
    assert table_under(template, f"## {CONTENT_TABLE}") == in_doc


def test_table_under_reads_the_rows_below_a_heading_up_to_the_first_other_line() -> None:
    doc = "# Doc\n\n## Homes\n\n| A  | B |\n| -- | - |\n| x  | `y` |\n\nText.\n\n| c | d |\n"

    assert table_under(doc, "## Homes") == [["A", "B"], ["x", "`y`"]]
