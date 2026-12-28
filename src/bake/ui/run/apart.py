import _thread
import importlib
import sys
import threading
from collections.abc import Callable
from contextvars import copy_context
from functools import partial
from typing import TypeVar

Made = TypeVar("Made")

# what `run()` itself uses: under Python's lazy imports, each would load at its first use
_LIGHT = (
    "bake.ui.line_parts",
    "bake.ui.open_lines",
    "bake.ui.plain_lines",
    "bake.ui.run.core",
    "bake.ui.run.lines",
    "bake.ui.run.main",
    "bake.ui.run.open_step",
    "bake.ui.run.options",
    "bake.ui.run.output",
    "bake.ui.run.plain",
    "bake.ui.run.result",
    "bake.ui.run.stopping",
    "bake.ui.run.workers",
    "bake.utils.constants",
    "bake.utils.environment",
)
# what a step or a batch draws with
STEP = (
    "bake.ui.console",
    "bake.ui.look",
    "bake.ui.run.display",
    "bake.ui.run.step",
    "bake.ui.run.window",
    "rich.console",
    "rich.control",
    "rich.live",
    "rich.live_render",
    "rich.text",
)
_loaded: set[str] = set()


# off the main thread: an import can swallow what a signal handler raises, and the run goes on
def load(*modules: str) -> None:
    missing = [name for name in (*_LIGHT, *modules) if name not in _loaded]
    if not missing:
        return
    job = partial(_import_all, missing)
    if _is_on_main() or all(name in sys.modules for name in missing):
        apart(job)
    else:
        _hearing_asks(job)
    _loaded.update(missing)


# on the main thread the job gets a thread of its own, and an exception ends the wait at once
def apart(job: Callable[[], Made]) -> Made:
    if not _is_on_main():
        return job()
    made: list[Made] = []
    errors: list[BaseException] = []
    ended = _thread.allocate_lock()
    ended.acquire()
    context = copy_context()

    def work() -> None:
        try:
            made.append(context.run(job))
        except BaseException as error:  # NOSONAR
            errors.append(error)
        finally:
            ended.release()

    _thread.start_new_thread(work, ())
    # in slices, since Windows takes no signal in an endless wait
    while not ended.acquire(timeout=0.1):
        pass  # NOSONAR
    if errors:
        raise errors[0]
    return made[0]


# no exception lands off the main thread, but a Ctrl-C has to be heard there too
def _hearing_asks(job: Callable[[], object]) -> None:
    from bake.ui.run.stopping import Asks  # pre-3.15-lazy
    from bake.ui.run.workers import workers  # pre-3.15-lazy

    workers([job], 1, Asks())


def _import_all(modules: list[str]) -> None:
    for name in modules:
        importlib.import_module(name)


def _is_on_main() -> bool:
    return threading.current_thread() is threading.main_thread()
