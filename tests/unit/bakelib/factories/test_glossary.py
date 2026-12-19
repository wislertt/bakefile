import re
from pathlib import Path

import pytest

from bakelib.factories import (
    BAKEFILE_TOPIC,
    FACTORY,
    FACTORY_SLOT,
    FACTORY_TERMS,
    GlossaryTerm,
    GlossaryTopic,
)
from tests.unit.bakelib.factories.utils import (
    HEADER,
    SHARED,
    MyBakebook,
    WithBakefileTopic,
    _bake,
    _editable,
)
from tests.utils.markdown import section


def _topics(project: Path) -> list[str]:
    return re.findall(r"^## (.+)$", (project / SHARED).read_text(encoding="utf-8"), re.MULTILINE)


def _terms(project: Path, topic: str) -> list[str]:
    topic_text = section((project / SHARED).read_text(encoding="utf-8"), topic)
    return re.findall(r"^\*\*(.+)\*\*:$", topic_text, re.MULTILINE)


class TestSharedGlossary:
    def test_ships_no_shared_glossary_by_default(self, project: Path) -> None:
        result = _bake(project, "mc", "sync")

        assert result.exit_code == 0, result.output
        assert not (project / SHARED).exists()
        assert "Shared glossary" not in (project / "GLOSSARY-MAP.md").read_text(encoding="utf-8")

    def test_a_topic_writes_the_shared_glossary(self, project: Path) -> None:
        result = _bake(project, "mc", "sync", bakebook=WithBakefileTopic)

        assert result.exit_code == 0, result.output
        text = (project / SHARED).read_text(encoding="utf-8")
        assert text.startswith(f"{HEADER}# Shared glossary\n")
        assert "Add new terms to this repo's own glossary" in text
        assert _topics(project) == ["Bakefile"]
        assert _terms(project, "Bakefile") == [
            "Bakebook",
            "Space",
            "Managed file",
            "Editable block",
            "Managed block",
        ]
        assert "https://bakefile.wisl.dev" in text

    def test_dropping_every_topic_deletes_the_shared_glossary(self, project: Path) -> None:
        _bake(project, "mc", "sync", bakebook=WithBakefileTopic)

        result = _bake(project, "mc", "sync")

        assert result.exit_code == 0, result.output
        assert not (project / SHARED).exists()

    def test_bakefile_expands_its_topic_with_the_factory_terms(self, project: Path) -> None:
        class BakefileRepo(MyBakebook):
            def _get_glossary_topics(self) -> list[GlossaryTopic]:
                return [BAKEFILE_TOPIC.with_terms(FACTORY, FACTORY_SLOT, *FACTORY_TERMS)]

        _bake(project, "mc", "sync", bakebook=BakefileRepo)

        assert _topics(project) == ["Bakefile"]
        assert _terms(project, "Bakefile") == [
            "Bakebook",
            "Space",
            "Managed file",
            "Editable block",
            "Managed block",
            "Factory",
            "Factory slot",
            "Ticket tracker",
            "Steering file",
            "Steering map",
            "Debrief",
        ]

    def test_with_terms_replaces_in_place_and_appends_in_order(self) -> None:
        sharper = GlossaryTerm("Space", "A Space, as this repo says it.", avoid="mixin")
        task = GlossaryTerm("Factory task", "One kind of agent run.")

        topic = BAKEFILE_TOPIC.with_terms(sharper, task)

        assert [t.name for t in topic.terms] == [
            "Bakebook",
            "Space",
            "Managed file",
            "Editable block",
            "Managed block",
            "Factory task",
        ]
        assert topic.terms[1] == sharper

    def test_with_terms_keeps_the_last_of_two_terms_with_one_name(self) -> None:
        first = GlossaryTerm("Widget", "A thing.")
        last = GlossaryTerm("Widget", "A better thing.")

        topic = GlossaryTopic("Mine").with_terms(first, last)

        assert topic.terms == (last,)

    def test_without_terms_removes_several(self) -> None:
        topic = BAKEFILE_TOPIC.without_terms("Space", "Managed block")

        assert [t.name for t in topic.terms] == ["Bakebook", "Managed file", "Editable block"]

    def test_without_terms_with_a_missing_name_fails_and_removes_nothing(self) -> None:
        topic = GlossaryTopic("Mine", terms=(GlossaryTerm("Widget", "A thing."),))

        with pytest.raises(ValueError, match="glossary topic 'Mine' has no term 'Gadget'"):
            topic.without_terms("Widget", "Gadget")
        assert [t.name for t in topic.terms] == ["Widget"]

    def test_a_child_factory_adds_a_topic_through_super(self, project: Path) -> None:
        class ChildFactory(WithBakefileTopic):
            def _get_glossary_topics(self) -> list[GlossaryTopic]:
                mine = GlossaryTopic(
                    "Billing",
                    intro="Words for money.",
                    terms=(GlossaryTerm("Invoice", "A request for payment.", avoid="bill"),),
                )
                return [*super()._get_glossary_topics(), mine]

        _bake(project, "mc", "sync", bakebook=ChildFactory)

        assert _topics(project) == ["Bakefile", "Billing"]
        assert (
            (project / SHARED)
            .read_text(encoding="utf-8")
            .endswith(
                "## Billing\n\nWords for money.\n\n**Invoice**:\nA request for payment.\n"
                "_Avoid_: bill\n"
            )
        )


MAP_HEAD = "# Glossary Map\n\n## Contexts\n\n"
SHARED_LINE = (
    "- [Shared glossary](./docs/reference/SHARED-GLOSSARY.md): the terms this repo shares with "
    "other repos, managed by bake; add new terms to one of this repo's own glossaries below, "
    "never to it\n"
)
HAND_MAP_ENTRIES = (
    "- `<vault>/repos/a/GLOSSARY.md`: the a repo\n- `<vault>/repos/b/GLOSSARY.md`: the b repo\n"
)
ROOT_ENTRY = "- [GLOSSARY.md](./GLOSSARY.md): this repo's own terms\n"


class TestGlossaryMap:
    def test_lists_only_the_root_glossary_by_default(self, project: Path) -> None:
        result = _bake(project, "mc", "sync")

        assert result.exit_code == 0, result.output
        assert (project / "GLOSSARY-MAP.md").read_text(
            encoding="utf-8"
        ) == f"{HEADER}{MAP_HEAD}{ROOT_ENTRY}"

    def test_lists_the_shared_glossary_first_when_there_is_one(self, project: Path) -> None:
        _bake(project, "mc", "sync", bakebook=WithBakefileTopic)

        assert (project / "GLOSSARY-MAP.md").read_text(encoding="utf-8") == (
            f"{HEADER}{MAP_HEAD}{SHARED_LINE}{ROOT_ENTRY}"
        )

    def test_never_writes_the_repo_glossary(self, project: Path) -> None:
        _bake(project, "mc", "sync")

        assert not (project / "GLOSSARY.md").exists()

    def test_edited_entries_survive_a_resync(self, project: Path) -> None:
        _bake(project, "mc", "sync")
        (project / "GLOSSARY-MAP.md").write_text(
            f"{HEADER}{MAP_HEAD}{HAND_MAP_ENTRIES}", encoding="utf-8"
        )

        _bake(project, "mc", "sync")

        assert (project / "GLOSSARY-MAP.md").read_text(
            encoding="utf-8"
        ) == f"{HEADER}{MAP_HEAD}{HAND_MAP_ENTRIES}"
        assert _editable(project, "GLOSSARY-MAP.md") == {"repo": HAND_MAP_ENTRIES}

    def test_takes_over_an_existing_map_and_keeps_its_entries(self, project: Path) -> None:
        (project / "GLOSSARY-MAP.md").write_text(f"{MAP_HEAD}{HAND_MAP_ENTRIES}", encoding="utf-8")

        result = _bake(project, "mc", "sync")

        assert result.exit_code == 0, result.output
        assert (project / "GLOSSARY-MAP.md").read_text(
            encoding="utf-8"
        ) == f"{HEADER}{MAP_HEAD}{HAND_MAP_ENTRIES}"

    def test_force_adds_the_shared_line_to_an_existing_map(self, project: Path) -> None:
        (project / "GLOSSARY-MAP.md").write_text(f"{MAP_HEAD}{HAND_MAP_ENTRIES}", encoding="utf-8")

        refused = _bake(project, "mc", "sync", bakebook=WithBakefileTopic)
        forced = _bake(project, "mc", "sync", "--force", bakebook=WithBakefileTopic)

        assert refused.exit_code == 2
        assert forced.exit_code == 0, forced.output
        assert (project / "GLOSSARY-MAP.md").read_text(encoding="utf-8") == (
            f"{HEADER}{MAP_HEAD}{SHARED_LINE}{HAND_MAP_ENTRIES}"
        )
