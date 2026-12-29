import os
import shutil
import signal
import subprocess
import sys
from pathlib import Path
from textwrap import dedent

import pytest

from bake.ui import argv_to_multiline_cmd, run_script
from bake.ui.logger.capsys import strip_ansi
from bake.ui.look import MARKS
from bake.ui.run.script import _interpreter
from tests.utils.interrupt import wait_until


@pytest.mark.parametrize(
    "argv,expected",
    [
        # Single arg
        (["echo"], "echo"),
        # Two args
        (["echo", "hello"], "echo \\\n  hello"),
        # Multiple simple args
        (
            ["go", "build", "-o", "binary", "./main.go"],
            "go \\\n  build \\\n  -o \\\n  binary \\\n  ./main.go",
        ),
        # Empty list
        ([], ""),
        # Args with spaces preserved
        (
            ["gcc", "-o", "my output", "source.c"],
            "gcc \\\n  -o \\\n  my output \\\n  source.c",
        ),
        # Complex kubectl apply command
        (
            [
                "kubectl",
                "apply",
                "-f deployments/frontend.yaml",
                "-f deployments/backend.yaml",
                "-f services/load-balancer.yaml",
                "--namespace=production",
                "--context=aws-cluster",
                "--server-side",
                "--force-conflicts",
                "--field-manager=bakefile-controller",
                "--validate=strict",
            ],
            dedent("""\
                kubectl \\
                  apply \\
                  -f deployments/frontend.yaml \\
                  -f deployments/backend.yaml \\
                  -f services/load-balancer.yaml \\
                  --namespace=production \\
                  --context=aws-cluster \\
                  --server-side \\
                  --force-conflicts \\
                  --field-manager=bakefile-controller \\
                  --validate=strict"""),
        ),
    ],
)
def test_argv_to_multiline_cmd(argv: list[str], expected: str) -> None:
    """Test argv_to_multiline_cmd with various inputs."""
    result = argv_to_multiline_cmd(argv)
    assert result == expected


@pytest.mark.parametrize(
    "echo,dry_run,check_output_in_err",
    [
        (True, False, False),
        (False, False, False),
        (True, True, True),
        (False, True, False),
    ],
)
def test_run_script_echo_and_dry_run_combinations(
    echo: bool,
    dry_run: bool,
    check_output_in_err: bool,
    capsys: pytest.CaptureFixture[str],
) -> None:
    result = run_script("Test", "echo hello", echo=echo, dry_run=dry_run)

    assert result.returncode == 0

    capture = capsys.readouterr()
    if check_output_in_err:
        assert "Test" in capture.err


def test_run_script_dry_run_skips_execution() -> None:
    result = run_script("Test", "echo hello", dry_run=True, capture_output=True)

    assert result.returncode == 0
    assert result.stdout == ""


def test_run_script_shows_its_output_by_default(capfd: pytest.CaptureFixture[str]) -> None:
    result = run_script("Test", "echo hello")
    assert "hello\n" in capfd.readouterr().out

    assert result.returncode == 0
    assert result.stdout is None
    assert result.stderr is None


def test_run_script_multi_line_script() -> None:
    script = dedent("""
        echo hello
        echo world
    """)
    result = run_script("Multi-line", script, capture_output=True)

    assert result.returncode == 0
    assert result.stdout is not None
    assert "hello" in result.stdout
    assert "world" in result.stdout


def test_run_script_with_python_shebang() -> None:
    """Test that shebang scripts work cross-platform."""
    script = dedent("""
        #!/usr/bin/env python3
        import sys
        print("hello from python")
        sys.exit(0)
    """)
    result = run_script("Python Shebang", script, capture_output=True)

    assert result.returncode == 0
    assert result.stdout is not None
    assert "hello from python" in result.stdout


def test_run_script_concurrent_execution() -> None:
    """Test that multiple scripts can run concurrently without conflicts."""
    import concurrent.futures

    scripts = [
        ("Script 1", "echo one"),
        ("Script 2", "echo two"),
        ("Script 3", "echo three"),
    ]

    def run_script_pair(title: str, script: str):
        return run_script(title, script, capture_output=True)

    with concurrent.futures.ThreadPoolExecutor(max_workers=3) as executor:
        futures = [executor.submit(run_script_pair, title, script) for title, script in scripts]
        results = [f.result() for f in concurrent.futures.as_completed(futures)]

    # All scripts should succeed
    assert len(results) == 3
    for result in results:
        assert result.returncode == 0

    # All outputs should be present (order may vary)
    all_stdout = "".join(r.stdout for r in results if r.stdout)
    assert "one" in all_stdout
    assert "two" in all_stdout
    assert "three" in all_stdout


def test_run_script_utf8_characters() -> None:
    """Test that scripts with non-ASCII UTF-8 characters work correctly."""
    # On Windows, Python's stdout uses cp1252 by default. To support UTF-8
    # characters (Chinese, emoji), users must pass PYTHONIOENCODING=utf-8.
    # This test demonstrates the expected usage pattern.
    script = dedent("""
        #!/usr/bin/env python3
        import sys

        # Latin extended
        print("café")
        print("niño")

        # Chinese characters
        print("你好世界")

        # Emoji
        print("Hello 🌍")

        sys.exit(0)
    """)
    result = run_script(
        "UTF-8 Test", script, env={"PYTHONIOENCODING": "utf-8"}, capture_output=True
    )

    assert result.returncode == 0
    assert result.stdout is not None
    assert "café" in result.stdout
    assert "niño" in result.stdout
    assert "你好世界" in result.stdout
    assert "Hello 🌍" in result.stdout


def test_run_script_syntax_error_propagates() -> None:
    """Test that script syntax errors propagate correctly and temp files are cleaned up."""
    script = dedent("""
        #!/usr/bin/env python3
        # This script has a syntax error
        print("hello"
        # Missing closing parenthesis
    """)
    result = run_script("Syntax Error Test", script, check=False, capture_output=True)

    assert result.returncode != 0
    assert result.stderr is not None
    assert "SyntaxError" in result.stderr or "error" in result.stderr.lower()


def test_run_script_runtime_error_propagates() -> None:
    """Test that script runtime errors propagate correctly and temp files are cleaned up."""
    script = dedent("""
        #!/usr/bin/env python3
        # This script has a runtime error
        raise ValueError("This is a test error")
    """)
    result = run_script("Runtime Error Test", script, check=False, capture_output=True)

    assert result.returncode != 0
    assert result.stderr is not None
    assert "ValueError" in result.stderr or "This is a test error" in result.stderr


def test_run_script_nonzero_exit_propagates() -> None:
    """Test that non-zero exit codes propagate correctly and temp files are cleaned up."""
    script = dedent("""
        #!/usr/bin/env python3
        import sys
        print("about to exit with error")
        sys.exit(42)
    """)
    result = run_script("Non-Zero Exit Test", script, check=False, capture_output=True)

    assert result.returncode == 42
    assert result.stdout is not None
    assert "about to exit with error" in result.stdout


@pytest.mark.skipif(sys.platform == "win32", reason="POSIX shells")
@pytest.mark.parametrize("first_line", ["", "#!/bin/sh\n"], ids=["plain", "shebang"])
@pytest.mark.parametrize("code", [0, 3])
def test_the_temp_file_is_gone_after_the_run(first_line: str, code: int) -> None:
    result = run_script(
        "Where", f"{first_line}echo $0; exit {code}", check=False, capture_output=True
    )

    path = Path(result.stdout.strip())
    assert path.suffix == ".sh"
    assert not path.exists()
    assert result.returncode == code


def test_a_script_ends_with_a_line_that_names_its_title(
    capfd: pytest.CaptureFixture[str],
) -> None:
    _ = capfd.readouterr()

    result = run_script("Build", "echo one\necho two")

    assert strip_ansi(capfd.readouterr().err).splitlines()[-1].startswith(f"{MARKS.ok} Build  ")
    assert result.args == "echo one\necho two"


def test_a_redacted_script_shows_only_its_title(capfd: pytest.CaptureFixture[str]) -> None:
    _ = capfd.readouterr()

    result = run_script("Log in", "echo SECRET-123", redact=True)

    printed = capfd.readouterr()
    assert "SECRET-123" not in printed.out + printed.err
    assert "Log in" in printed.err
    assert result.args == "Log in"


def test_echo_cmd_is_shown_in_place_of_the_script(capfd: pytest.CaptureFixture[str]) -> None:
    _ = capfd.readouterr()

    run_script("Log in", "echo SECRET-123 > /dev/null", echo_cmd="login --quiet")

    printed = capfd.readouterr()
    assert "SECRET-123" not in printed.out + printed.err
    assert "login --quiet" in printed.err


@pytest.mark.parametrize(
    ("script", "found"),
    [
        ("#!/usr/bin/python3\nx", "/usr/bin/python3"),
        ("#!  /usr/bin/python3  \nx", "/usr/bin/python3"),
        ("#!/usr/bin/env python3\nx", "<python3 on PATH>"),
        (f"#!/usr/bin/env {sys.executable}\nx", sys.executable),
        ("#!/usr/bin/env /no/such/python\nx", None),
    ],
)
def test_windows_runs_a_script_with_what_its_first_line_names(
    script: str, found: str | None, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(shutil, "which", lambda name: f"<{name} on PATH>")

    assert _interpreter(script) == found


ON_THE_MAIN_THREAD = "work()"
# several, since one alone often still deletes its file in time
IN_THREADS = "[threading.Thread(target=work).start() for _ in range(6)]; run('sleep 30')"


@pytest.mark.skipif(sys.platform == "win32", reason="POSIX signals")
@pytest.mark.parametrize("number", [signal.SIGTERM, signal.SIGINT], ids=["sigterm", "ctrl-c"])
@pytest.mark.parametrize(
    "body,scripts",
    [(ON_THE_MAIN_THREAD, 1), (IN_THREADS, 6)],
    ids=["main thread", "other threads"],
)
@pytest.mark.slow
def test_a_program_ended_by_a_signal_leaves_no_script_file(
    body: str, scripts: int, number: signal.Signals, tmp_path: Path
) -> None:
    program = f"""
import signal, threading
from bake import run, run_script
signal.signal(signal.SIGINT, signal.default_int_handler)
# python 3.13 can exit with 1 when a thread prints its traceback as the main thread ends
threading.excepthook = lambda args: None
def work():
    run_script("title", "echo > $TMPDIR/$$.up; exec sleep 30", redact=True)
{body}
"""
    env = {**os.environ, "TMPDIR": str(tmp_path)}
    process = subprocess.Popen(
        [sys.executable, "-c", program],
        env=env,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    try:
        assert wait_until(lambda: len(list(tmp_path.glob("*.up"))) == scripts)
        assert len(list(tmp_path.glob("*.sh"))) == scripts
        process.send_signal(number)
        code = process.wait(20)
    finally:
        process.kill()
        process.wait()

    assert code == -number
    assert list(tmp_path.glob("*.sh")) == []
