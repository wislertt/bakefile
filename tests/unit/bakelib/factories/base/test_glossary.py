from pathlib import Path

import pytest

from bake import Context
from bake.cli.common.context import context
from bake.ui.logger import strip_ansi
from bakelib import BaseFactory, LocalMarkdownTrackerFactory
from bakelib.factories import GlossaryContext, GlossaryTerm, GlossaryTopic
from tests.utils.cli import RunCli, exit_code

HEADER = '<!-- managed by bakefile; edit only the parts marked "editable" -->'
SPEC = GlossaryTerm("Spec", "What one feature does and why.", "PRD")
TICKET = GlossaryTerm("Ticket", "One unit of work.", "task")
TOPIC = GlossaryTopic("Factory", (SPEC, TICKET))


class TestGlossaryTopic:
    def test_with_term_replaces_a_term_of_the_same_name_in_place(self) -> None:
        spec = GlossaryTerm("Spec", "The agreed feature description.")

        assert TOPIC.with_term(spec).terms == (spec, TICKET)

    def test_with_term_appends_a_new_term(self) -> None:
        frontier = GlossaryTerm("Frontier", "The tickets ready to work.")

        assert TOPIC.with_term(frontier).terms == (SPEC, TICKET, frontier)

    def test_without_term_drops_the_named_term(self) -> None:
        assert TOPIC.without_term("Spec").terms == (TICKET,)

    def test_without_term_raises_for_a_name_the_topic_lacks(self) -> None:
        with pytest.raises(KeyError, match="Specs"):
            TOPIC.without_term("Specs")

    def test_the_topic_itself_is_left_unchanged(self) -> None:
        TOPIC.with_term(GlossaryTerm("Spec", "Other."))
        TOPIC.without_term("Ticket")

        assert TOPIC.terms == (SPEC, TICKET)


class MyBakebook(LocalMarkdownTrackerFactory, BaseFactory):
    bake_manage_content: bool = True


class TwoContexts(MyBakebook):
    def _get_glossary_contexts(self) -> dict[str, GlossaryContext]:
        topics = tuple(self._get_glossary_topics().values())
        return {
            "ordering": GlossaryContext("Ordering", "src/ordering/GLOSSARY.md", "Orders.", topics),
            "billing": GlossaryContext("Billing", "src/billing/GLOSSARY.md", "Invoices."),
        }


@pytest.fixture
def project(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.chdir(tmp_path)
    return tmp_path


@pytest.fixture
def ctx(project: Path) -> Context:
    return context(chdir=project, dry_run=False)


class TestRootGlossary:
    def test_sync_writes_the_shared_language_below_the_repo_terms(
        self, ctx: Context, project: Path
    ) -> None:
        with ctx:
            MyBakebook().managed_content_sync()

        text = (project / "GLOSSARY.md").read_text()
        assert text.startswith(HEADER)
        assert text.index("## Language") < text.index("## Shared language")
        assert text.index("## Shared language") < text.index("### Factory\n\n**Factory**:\n")
        assert "_Avoid_: " in text

    def test_repo_terms_in_the_terms_block_survive_a_sync(
        self, ctx: Context, project: Path
    ) -> None:
        with ctx:
            MyBakebook().managed_content_sync()
        glossary = project / "GLOSSARY.md"
        text = glossary.read_text()
        start = text.index("## Language\n\n") + len("## Language\n\n")
        end = text.index("\n## Shared language")
        glossary.write_text(text[:start] + "**Widget**:\nA thing.\n" + text[end:])

        with ctx:
            MyBakebook().managed_content_sync()

        assert "**Widget**:\nA thing.\n\n## Shared language" in glossary.read_text()

    def test_a_hand_edit_of_the_shared_language_is_drift_and_reverted_on_sync(
        self, project: Path, capsys: pytest.CaptureFixture
    ) -> None:
        with context(chdir=project, dry_run=False):
            MyBakebook().managed_content_sync()
        glossary = project / "GLOSSARY.md"
        synced = glossary.read_text()
        glossary.write_text(synced.replace("**Spec**:\n", "**Spec**:\nMy own wording.\n"))
        capsys.readouterr()

        with context(chdir=project, dry_run=True):
            code = exit_code(lambda: MyBakebook().lint())
        with context(chdir=project, dry_run=False):
            MyBakebook().managed_content_sync()

        err = strip_ansi(capsys.readouterr().err)
        assert code == 1
        assert "GLOSSARY.md: drift" in err
        assert "rewritten" in err
        assert glossary.read_text() == synced


class TestContexts:
    def test_each_context_gets_its_own_glossary_with_its_topics(
        self, ctx: Context, project: Path
    ) -> None:
        with ctx:
            TwoContexts().managed_content_sync()

        ordering = (project / "src/ordering/GLOSSARY.md").read_text()
        billing = (project / "src/billing/GLOSSARY.md").read_text()
        assert "# Ordering\n\nOrders.\n" in ordering
        assert "### Factory" in ordering
        assert "# Billing\n\nInvoices.\n" in billing
        assert "### Factory" not in billing
        assert not (project / "GLOSSARY.md").exists()

    def test_the_map_lists_every_context(self, ctx: Context, project: Path) -> None:
        with ctx:
            TwoContexts().managed_content_sync()

        text = (project / "GLOSSARY-MAP.md").read_text()
        assert "- [Ordering](./src/ordering/GLOSSARY.md): Orders.\n" in text
        assert "- [Billing](./src/billing/GLOSSARY.md): Invoices.\n" in text
        assert "## Relationships" in text

    def test_one_context_has_no_map(self, ctx: Context, project: Path) -> None:
        with ctx:
            MyBakebook().managed_content_sync()

        assert not (project / "GLOSSARY-MAP.md").exists()


ONE_CONTEXT = """\
from bakelib import BaseFactory, LocalMarkdownTrackerFactory
from bakelib.factories import GlossaryTerm


class MyBakebook(LocalMarkdownTrackerFactory, BaseFactory):
    bake_manage_content: bool = True

    def _get_glossary_topics(self):
        topics = super()._get_glossary_topics()
        spec = GlossaryTerm("Spec", "Our own wording for a spec.", "brief")
        return {**topics, "Factory": topics["Factory"].with_term(spec)}


bakebook = MyBakebook()
"""

TWO_CONTEXTS = """\
from bakelib import BaseFactory, LocalMarkdownTrackerFactory
from bakelib.factories import GlossaryContext


class MyBakebook(LocalMarkdownTrackerFactory, BaseFactory):
    bake_manage_content: bool = True

    def _get_glossary_contexts(self):
        return {{
            "ordering": GlossaryContext("Ordering", "{ordering}", "Orders."),
            "billing": GlossaryContext("Billing", "{billing}", "Invoices."),
        }}


bakebook = MyBakebook()
"""


class TestGlossaryThroughBake:
    def test_an_override_in_bakefile_py_changes_the_shared_term(
        self, run_cli: RunCli, tmp_path: Path
    ) -> None:
        (tmp_path / "bakefile.py").write_text(ONE_CONTEXT)

        result = run_cli("bake", tmp_path, ["mc", "sync"])

        assert result.exit_code == 0, result.out + result.err
        text = (tmp_path / "GLOSSARY.md").read_text()
        assert "**Spec**:\nOur own wording for a spec.\n_Avoid_: brief\n" in text
        assert "**Frontier**:" in text

    def test_the_map_appears_with_a_second_context_and_goes_with_it(
        self, run_cli: RunCli, tmp_path: Path
    ) -> None:
        bakefile = tmp_path / "bakefile.py"
        bakefile.write_text(
            TWO_CONTEXTS.format(ordering="GLOSSARY.md", billing="billing/GLOSSARY.md")
        )
        run_cli("bake", tmp_path, ["mc", "sync"])
        assert (tmp_path / "GLOSSARY-MAP.md").is_file()

        bakefile.write_text(ONE_CONTEXT)
        result = run_cli("bake", tmp_path, ["mc", "sync"])

        assert result.exit_code == 0, result.out + result.err
        assert not (tmp_path / "GLOSSARY-MAP.md").exists()
        assert not (tmp_path / "billing/GLOSSARY.md").exists()
        assert (tmp_path / "GLOSSARY.md").is_file()

    def test_two_contexts_at_one_path_fail_at_load(self, run_cli: RunCli, tmp_path: Path) -> None:
        (tmp_path / "bakefile.py").write_text(
            TWO_CONTEXTS.format(ordering="GLOSSARY.md", billing="GLOSSARY.md")
        )

        result = run_cli("bake", tmp_path, ["tools"])

        assert result.exit_code != 0
        output = result.out + result.err
        assert "'ordering' and 'billing'" in output
        assert "GLOSSARY.md" in output
