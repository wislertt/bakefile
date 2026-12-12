from bakelib.spaces.base import CiStep, TokenPermission
from bakelib.spaces.base.steps import TokenAccess
from bakelib.spaces.github_actions.shared_ci import CallerNeeds, permissions_key


def _step(scope: str, access: TokenAccess, why: str) -> CiStep:
    return CiStep(hook="after_test", text="", permissions={scope: TokenPermission(access, why)})


def _key(*steps: CiStep) -> str:
    needs = CallerNeeds()
    for step in steps:
        needs.add(step)
    return permissions_key(needs.permissions)


def test_no_permissions_render_no_key() -> None:
    assert _key(CiStep(hook="after_test", text="")) == ""


def test_a_key_grants_contents_read_for_checkout() -> None:
    assert _key(_step("id-token", "write", "upload by OIDC")) == (
        "permissions:\n    contents: read\n    id-token: write # upload by OIDC\n"
    )


def test_a_declared_contents_scope_replaces_the_added_read() -> None:
    assert _key(_step("contents", "write", "push tags")) == (
        "permissions:\n    contents: write # push tags\n"
    )


def test_write_arriving_after_read_wins_with_its_own_reason() -> None:
    key = _key(
        _step("pull-requests", "read", "list PRs"), _step("pull-requests", "write", "comment")
    )
    assert "    pull-requests: write # comment\n" in key


def test_read_arriving_after_write_keeps_the_write() -> None:
    key = _key(
        _step("pull-requests", "write", "comment"), _step("pull-requests", "read", "list PRs")
    )
    assert "    pull-requests: write # comment\n" in key


def test_same_access_joins_reasons() -> None:
    key = _key(_step("id-token", "write", "codecov"), _step("id-token", "write", "sonar"))
    assert "    id-token: write # codecov; sonar\n" in key


def test_a_repeated_reason_is_listed_once() -> None:
    key = _key(
        _step("id-token", "write", "codecov"),
        _step("id-token", "write", "sonar"),
        _step("id-token", "write", "codecov"),
    )
    assert "    id-token: write # codecov; sonar\n" in key
