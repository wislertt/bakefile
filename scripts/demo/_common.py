from bake import CliTask

DEMO = "demo"
DEMO_FAILING = (
    "echo out; sleep 0.3; echo 'warning: lockfile is stale' >&2; sleep 0.2;"
    " echo 'out again'; echo 'error: boom (from stderr)' >&2; exit 3"
)
# Shared by every batch scene, so each look is compared on the same entries.
DEMO_PASSING = {
    # quiet: prints nothing, so a streamed sequential run shows it as one result line
    "quiet": "sleep 1",
    "simple": "sleep 0.8; printf '\\033[32mgreen\\033[0m raw output\\n'; sleep 0.4; echo done",
    "python_package": "echo resolving; sleep 1.2; echo built",
    "docs": "sleep 0.6; for i in 1 2 3; do printf '\\rprogress %s/3' $i; sleep 0.3; done; echo",
}
DEMO_WITH_FAILURE = {**DEMO_PASSING, "python_package": DEMO_FAILING}
# long enough to scroll the collapse window
DEMO_LONG = 'for i in $(seq 1 16); do echo "step $i/16: building module_$i"; sleep 0.15; done'
# prints the terminal device, or `not a tty` without one (CI, piped)
DEMO_TTY = "tty || true"
DEMO_LONG_FAILING = (
    'for i in $(seq 1 12); do echo "step $i/16: building module_$i"; sleep 0.15; done;'
    " echo 'error: module_12 failed to compile' >&2; exit 2"
)


def demo_tasks(scripts: dict[str, str]) -> list[CliTask]:
    return [
        CliTask(f"examples/{name.replace('_', '-')}", script) for name, script in scripts.items()
    ]
