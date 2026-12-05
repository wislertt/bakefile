import functools
import shlex
from collections.abc import Callable, Sequence
from typing import ParamSpec, TypeVar

from bake import CliTask, command, console

DEMO = "demo"


# off a terminal, or under `demo all --fast`, nothing waits: a log gains nothing from the pause
_pausing = [console.err.is_interactive]


def skip_pauses() -> None:
    _pausing[0] = False


def pause(seconds: float) -> str:
    return f"sleep {seconds}" if _pausing[0] else "true"


def demo_failing() -> str:
    return (
        f"echo out; {pause(0.3)}; echo 'warning: lockfile is stale' >&2; {pause(0.2)};"
        " echo 'out again'; echo 'error: boom (from stderr)' >&2; exit 3"
    )


# Shared by every batch scene, so each look is compared on the same entries.
def demo_passing() -> dict[str, str]:
    return {
        # quiet: prints nothing, so a streamed sequential run shows it as one result line
        "quiet": pause(1),
        "simple": (
            f"{pause(0.8)}; printf '\\033[32mgreen\\033[0m raw output\\n'; {pause(0.4)}; echo done"
        ),
        "python_package": f"echo resolving; {pause(1.2)}; echo built",
        "docs": (
            f"{pause(0.6)}; for i in 1 2 3; do printf '\\rprogress %s/3' $i; {pause(0.3)}; done;"
            " echo"
        ),
    }


def demo_with_failure() -> dict[str, str]:
    return {**demo_passing(), "python_package": demo_failing()}


# long enough to scroll the collapse window
def demo_long() -> str:
    return f'for i in $(seq 1 16); do echo "step $i/16: building module_$i"; {pause(0.15)}; done'


def demo_long_failing() -> str:
    return (
        f'for i in $(seq 1 12); do echo "step $i/16: building module_$i"; {pause(0.15)}; done;'
        " echo 'error: module_12 failed to compile' >&2; exit 2"
    )


# prints the terminal device, or `not a tty` without one (CI, piped)
DEMO_TTY = "tty || true"


def demo_tasks(scripts: dict[str, str]) -> list[CliTask]:
    return [
        CliTask(f"examples/{name.replace('_', '-')}", script) for name, script in scripts.items()
    ]


# counted so `bake demo all` can fail a scene that printed no `$ ...` line
_shown_lines: list[str] = []


def show_command(line: str, *, api: str | None = None) -> None:
    console.echo(f"$ {line}", stderr=True, style="bold", markup=False, highlight=False)
    if api:
        console.echo(api, stderr=True, style="dim", markup=False, highlight=False)
    _shown_lines.append(line)


def shown_count() -> int:
    return len(_shown_lines)


# the scenes running now, innermost last, so a scene's `$ ...` line names its own command
_scenes: list[str] = []
P = ParamSpec("P")
R = TypeVar("R")


def scene(name: str, *, help: str) -> Callable[[Callable[P, R]], Callable[P, R]]:
    def decorator(func: Callable[P, R]) -> Callable[P, R]:
        @functools.wraps(func)
        def in_scene(*args: P.args, **kwargs: P.kwargs) -> R:
            _scenes.append(name)
            try:
                return func(*args, **kwargs)
            finally:
                _scenes.pop()

        return command(name=name, group_name=DEMO, help=help)(in_scene)

    return decorator


def show_scene(*flags: str, api: str | None = None) -> None:
    show_command(" ".join(["bake demo", _scenes[-1], *flags]), api=api)


def stepped_flags(
    *,
    fast: int = 0,
    slow: int = 0,
    tier: Sequence[str] | None = None,
    all_tiers: bool = False,
    include: Sequence[str] | None = None,
    exclude: Sequence[str] | None = None,
    plan: bool = False,
    fail_fast: bool = False,
    concurrency: int = 0,
    verbose: bool = False,
) -> list[str]:
    return [
        *(["-" + "f" * fast] if fast else []),
        *(["-" + "s" * slow] if slow else []),
        *(f"--tier {shlex.quote(name)}" for name in tier or ()),
        *(["-a"] if all_tiers else []),
        *(f"--include {shlex.quote(name)}" for name in include or ()),
        *(f"--exclude {shlex.quote(name)}" for name in exclude or ()),
        *(["--plan"] if plan else []),
        *(["--fail-fast"] if fail_fast else []),
        *([f"-c {concurrency}"] if concurrency else []),
        *(["-v"] if verbose else []),
    ]
