import re
from collections.abc import Generator
from contextlib import contextmanager

import pytest

from bakelib import Step, Steps
from bakelib.spaces.base.steps import StepsError

PHASES = ("prepare", "compile", "check")


def _noop() -> None: ...


@contextmanager
def _bump() -> Generator[None]:
    yield


def _build() -> Steps[Step]:
    return Steps(
        {
            "clean": Step(_noop, at="prepare"),
            "wheel": Step(_noop, at="compile"),
            "wheel-check": Step(_noop, at="check"),
        },
        phases=PHASES,
    )


def test_a_context_is_read_by_name_with_its_phases_and_help() -> None:
    steps = _build().add_context(
        "build-version", _bump, phases=("compile", "check"), help="Write the version"
    )

    context = steps.contexts["build-version"]
    assert list(steps.contexts) == ["build-version"]
    assert context.create_context is _bump
    assert context.phases == ("compile", "check")
    assert context.help == "Write the version"


def test_a_context_over_a_phase_that_does_not_exist_fails_by_name() -> None:
    with pytest.raises(StepsError) as error:
        _build().add_context("build-version", _bump, phases=("compil",))

    assert str(error.value) == (
        "Context 'build-version' spans 'compil', which is no phase. Did you mean 'compile'? "
        "Phases: prepare, compile, check."
    )


def test_a_context_name_is_declared_once() -> None:
    steps = _build().add_context("build-version", _bump)

    with pytest.raises(StepsError) as error:
        steps.add_context("build-version", _bump)

    assert str(error.value) == "Context 'build-version' already exists. Contexts: build-version."


def test_a_command_with_no_phases_takes_only_a_whole_command_context() -> None:
    steps = Steps({"upload": Step(_noop)})

    with pytest.raises(StepsError) as error:
        steps.add_context("upload-version", _bump, phases=("upload",))

    assert str(error.value) == (
        "This command has no phases, so context 'upload-version' cannot use phases=."
    )


def test_replace_context_changes_only_what_it_is_given() -> None:
    @contextmanager
    def other() -> Generator[None]:
        yield

    steps = _build().add_context("build-version", _bump, phases=("compile",), help="Bump")

    steps.replace_context("build-version", phases=("compile", "check"))
    assert steps.contexts["build-version"].create_context is _bump
    assert steps.contexts["build-version"].phases == ("compile", "check")
    assert steps.contexts["build-version"].help == "Bump"

    steps.replace_context("build-version", other, help=None)
    assert steps.contexts["build-version"].create_context is other
    assert steps.contexts["build-version"].phases == ("compile", "check")
    assert steps.contexts["build-version"].help is None


@pytest.mark.parametrize("verb", ["replace_context", "remove_context"])
def test_replace_and_remove_fail_on_a_context_that_does_not_exist(verb: str) -> None:
    steps = _build().add_context("build-version", _bump)

    with pytest.raises(StepsError) as error:
        getattr(steps, verb)("build-versio")

    assert str(error.value) == (
        "No context named 'build-versio'. Did you mean 'build-version'? Contexts: build-version."
    )


def test_remove_context_drops_it() -> None:
    steps = _build().add_context("build-version", _bump).remove_context("build-version")

    assert dict(steps.contexts) == {}


def test_a_collection_rebuilt_from_a_parents_keeps_its_contexts() -> None:
    parent = _build().add_context("build-version", _bump, phases=("compile", "check"))

    rebuilt = Steps(parent, phases=("prepare", "compile", "gate", "check"))

    assert dict(rebuilt.contexts) == dict(parent.contexts)


def _service() -> Steps[Step]:
    return Steps(
        {name: Step(_noop, at=name) for name in ("prepare", "release", "verify", "report")},
        phases=("prepare", "release", "verify", "report"),
    )


def test_contexts_that_overlap_without_one_holding_the_other_fail_naming_both() -> None:
    steps = (
        _service()
        .add_context("impersonation", _bump, phases=("release", "verify"))
        .add_context("audit-log", _bump, phases=("report", "verify"))
    )

    with pytest.raises(StepsError) as error:
        steps.context_spans()

    assert str(error.value) == (
        "Contexts 'impersonation' (release to verify) and 'audit-log' (verify to report) "
        "overlap, and neither holds the other. One must close before the other opens, "
        "or span all of it."
    )


def test_spans_cover_every_phase_between_the_edges_outer_first() -> None:
    steps = (
        _service()
        .add_context("port-forward", _bump, phases=("verify",))
        .add_context("impersonation", _bump, phases=("verify", "release"))
        .add_context("same-as-impersonation", _bump, phases=("release", "verify"))
        .add_context("whole", _bump)
        .add_phase("rollout", after="release")
    )

    assert [(span.name, span.phases) for span in steps.context_spans()] == [
        ("whole", ("prepare", "release", "rollout", "verify", "report")),
        ("impersonation", ("release", "rollout", "verify")),
        ("same-as-impersonation", ("release", "rollout", "verify")),
        ("port-forward", ("verify",)),
    ]


def test_a_whole_command_context_of_a_command_with_no_phases_spans_its_steps() -> None:
    steps = Steps({"upload": Step(_noop)}).add_context("upload-version", _bump)

    assert [(span.name, span.phases) for span in steps.context_spans()] == [
        ("upload-version", (None,))
    ]


def _member(command: str, steps: Steps[Step]) -> Steps[Step]:
    steps.command = command
    return steps


def _deploy() -> Steps[Step]:
    return _member("deploy", Steps({"upload": Step(_noop), "tag": Step(_noop)}))


def test_a_join_carries_each_members_contexts_over_its_prefixed_phases() -> None:
    build = _member("build", _build().add_context("build-version", _bump, phases=("compile",)))
    whole_build = _member("build", _build().add_context("whole-build", _bump))
    deploy = _deploy().add_context("upload-version", _bump, help="Bump")

    joined = Steps.join(build, deploy).add_phase("gate", after="build:check")
    whole = Steps.join(whole_build, _deploy()).add_phase("gate", after="build:check")

    assert [(span.name, span.phases) for span in joined.context_spans()] == [
        ("build-version", ("build:compile",)),
        ("upload-version", ("deploy",)),
    ]
    assert joined.contexts["upload-version"].help == "Bump"
    assert [(span.name, span.phases) for span in whole.context_spans()] == [
        ("whole-build", ("build:prepare", "build:compile", "build:check")),
    ]


def test_a_context_name_in_two_member_commands_cannot_be_joined() -> None:
    build = _member("build", _build().add_context("version", _bump))
    deploy = _deploy().add_context("version", _bump)

    with pytest.raises(StepsError) as error:
        Steps.join(build, deploy)

    assert str(error.value) == (
        "Context 'version' is in both 'build' and 'deploy', so they cannot be joined. "
        "Rename one of the two after what it serves."
    )


def test_a_rebuild_that_drops_a_contexts_phase_fails_by_name() -> None:
    parent = Steps(
        {"clean": Step(_noop, at="prepare"), "wheel": Step(_noop, at="compile")}, phases=PHASES
    ).add_context("build-version", _bump, phases=("compile", "check"))

    with pytest.raises(StepsError, match=re.escape("Context 'build-version' spans 'check'")):
        Steps(parent, phases=("prepare", "compile"))
