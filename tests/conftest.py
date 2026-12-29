import os
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from bakelib import suppress
from tests.utils.cli import CaptureOutput, RunCli, run_cli
from tests.utils.fixtures import (
    complex_vars_project,
    ctx_test_project,
    default_sigint,
    disable_colors,
    disable_script_env_cleanup,
    disable_script_env_warning,
    empty_project_folder,
    empty_project_folder_no_inline,
    get_project_env,
    hide_dotenv_file,
    isolate_github_actions,
    isolate_global_config_dir,
    isolate_virtual_env,
    isolated_uv_cache,
    let_threads_run,
    new_folder,
    no_bakebook_dir,
    no_bakefile_dir,
    no_stray_parent_bakefile,
    prevent_reinvocation,
    reset_cwd,
    tmp_path,
    uv_project_folder,
    uv_project_folder_with_deps,
    uv_project_folder_without_dep,
)
from tests.utils.misc import (
    auto_cleanup_keyring,
    examples_python_package_dir,
    examples_simple_dir,
    mock_ctx,
    reset_all_logger_state,
)
from tests.utils.text_encoding import refuse_default_encoding_for_non_ascii

REPO_UV_LOCK = Path(__file__).parent.parent / "uv.lock"
_repo_uv_lock_at_start: bytes | None = None


def pytest_configure(config: pytest.Config) -> None:
    global _repo_uv_lock_at_start
    suppress.all()
    # with UV_EXCLUDE_NEWER, a uv command run in the repo rewrites its uv.lock
    _repo_uv_lock_at_start = REPO_UV_LOCK.read_bytes() if REPO_UV_LOCK.exists() else None
    # before any fixture, so wider-scoped builds skip a dependency mid-release too
    # a whole hour, not a moving "1 hour", which would pass between two files of one release
    # an xdist worker inherits it, so all workers of a run share one cutoff
    if not hasattr(config, "workerinput"):
        cutoff = (datetime.now(UTC) - timedelta(hours=1)).replace(minute=0, second=0, microsecond=0)
        os.environ["UV_EXCLUDE_NEWER"] = cutoff.isoformat()
    # the cutoff is per file, so an sdist can pass while its wheel does not; never build zerv
    os.environ["UV_NO_BUILD_PACKAGE"] = "zerv-version"
    encoding_check = pytest.MonkeyPatch()
    refuse_default_encoding_for_non_ascii(encoding_check)
    config.add_cleanup(encoding_check.undo)


def pytest_sessionfinish(session: pytest.Session) -> None:
    lock_now = REPO_UV_LOCK.read_bytes() if REPO_UV_LOCK.exists() else None
    if lock_now == _repo_uv_lock_at_start:
        return
    reporter = session.config.pluginmanager.get_plugin("terminalreporter")
    if reporter is not None:
        reporter.ensure_newline()
        reporter.write_line(
            f"FAILED: the test run changed {REPO_UV_LOCK}: a test ran uv in the repo",
            red=True,
        )
    session.exitstatus = pytest.ExitCode.TESTS_FAILED


__all__ = [
    "CaptureOutput",
    "RunCli",
    "auto_cleanup_keyring",
    "complex_vars_project",
    "ctx_test_project",
    "default_sigint",
    "disable_colors",
    "disable_script_env_cleanup",
    "disable_script_env_warning",
    "empty_project_folder",
    "empty_project_folder_no_inline",
    "examples_python_package_dir",
    "examples_simple_dir",
    "get_project_env",
    "hide_dotenv_file",
    "isolate_github_actions",
    "isolate_global_config_dir",
    "isolate_virtual_env",
    "isolated_uv_cache",
    "let_threads_run",
    "mock_ctx",
    "new_folder",
    "no_bakebook_dir",
    "no_bakefile_dir",
    "no_stray_parent_bakefile",
    "prevent_reinvocation",
    "reset_all_logger_state",
    "reset_cwd",
    "run_cli",
    "tmp_path",
    "uv_project_folder",
    "uv_project_folder_with_deps",
    "uv_project_folder_without_dep",
]
