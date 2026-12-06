import importlib.util
import logging
import sys
import threading
from collections.abc import Callable
from importlib.abc import MetaPathFinder
from importlib.machinery import ModuleSpec
from types import ModuleType
from typing import Any

_lock = threading.RLock()
_pending: Callable[[], None] | None = None


def setup_logging_when_needed(global_min_log_level: int, **setup_kwargs: Any) -> None:
    def setup() -> None:
        from bake.ui.logger.setup import setup_logging

        setup_logging(global_min_log_level=global_min_log_level, **setup_kwargs)

    global _pending
    with _lock:
        _pending = None
        if "loguru" in sys.modules:
            setup()
            return
        _pending = setup
        reset_all_logging_states()
        handler = _SetupOnFirstRecord(level=global_min_log_level)
        logging.basicConfig(handlers=[handler], level=0, force=True)
        if not any(isinstance(finder, _SetupOnLoguruImport) for finder in sys.meta_path):
            sys.meta_path.insert(0, _SetupOnLoguruImport())


def reset_all_logging_states():
    logging.root.handlers.clear()
    logging.root.setLevel(logging.NOTSET)
    for _logger in logging.Logger.manager.loggerDict.values():
        if isinstance(_logger, logging.Logger):
            _logger.handlers.clear()
            _logger.setLevel(logging.NOTSET)


def cancel_pending_setup() -> None:
    global _pending
    with _lock:
        _pending = None


def run_pending_setup() -> None:
    global _pending
    with _lock:
        setup, _pending = _pending, None
        if setup is not None:
            setup()


class _SetupOnFirstRecord(logging.Handler):
    # only records at or above the minimum level reach it, so a silent run never imports loguru
    def emit(self, record: logging.LogRecord) -> None:
        run_pending_setup()
        for handler in logging.root.handlers:
            if handler is not self and record.levelno >= handler.level:
                handler.handle(record)


class _SetupOnLoguruImport(MetaPathFinder):
    # loguru imported by a task (not through bake) must log with bake's config, not its default
    def find_spec(
        self,
        fullname: str,
        _path: Any = None,
        _target: ModuleType | None = None,
    ) -> ModuleSpec | None:
        if fullname != "loguru":
            return None
        sys.meta_path.remove(self)
        spec = importlib.util.find_spec(fullname)
        if spec is None or spec.loader is None:
            return spec
        exec_module = spec.loader.exec_module

        def exec_then_setup(module: ModuleType) -> None:
            exec_module(module)
            run_pending_setup()

        spec.loader.exec_module = exec_then_setup
        return spec
