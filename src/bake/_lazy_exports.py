from importlib import import_module
from types import ModuleType
from typing import Any


def load(module: str) -> ModuleType:
    try:
        return import_module(module)
    except AttributeError as error:
        # raised from a module `__getattr__`, it would read as "cannot import name"
        raise RuntimeError(f"{module} failed to load: {error}") from error


# a property wins over the submodule of the same name, which Python 3.15 writes into the
# package's `__dict__` without calling `__setattr__` when a lazy import resolves
def function_over_submodule(package: str, name: str) -> Any:
    patched: list[Any] = []

    def get(_: ModuleType) -> Any:
        return patched[0] if patched else getattr(load(f"{package}.{name}"), name)

    def put(_: ModuleType, value: Any) -> None:
        if isinstance(value, ModuleType):
            patched.clear()
            return
        load(f"{package}.{name}")  # binds the submodule now, so that cannot undo the patch
        patched[:] = [value]

    def delete(_: ModuleType) -> None:
        patched.clear()

    return property(get, put, delete)
