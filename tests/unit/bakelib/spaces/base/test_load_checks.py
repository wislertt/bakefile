from typing import Any

import pytest
from pydantic import PrivateAttr

from bake import Bakebook
from bake.steps.init import InitStep, base_init_steps
from bake.steps.steps import Steps
from bake.utils.exceptions import BakebookError
from bakelib import SecretUtils
from bakelib.spaces.base import BaseSpace


class FilesSpace(BaseSpace):
    files_only = True


class OwnInitSteps(Bakebook):
    def get_init_steps(self) -> Steps[InitStep]:
        return base_init_steps()


class OwnPostInit(Bakebook):
    def model_post_init(self, _context: Any, /) -> None:
        pass


class OwnPrivateAttribute(Bakebook):
    _state: int = PrivateAttr(default=0)


MIXINS = [SecretUtils, OwnInitSteps, OwnPostInit, OwnPrivateAttribute]


@pytest.mark.parametrize("mixin", MIXINS)
@pytest.mark.parametrize("space_first", [True, False])
def test_a_space_is_checked_at_load_beside_any_mixin(
    mixin: type[Bakebook], space_first: bool
) -> None:
    bases = (FilesSpace, mixin) if space_first else (mixin, FilesSpace)
    with pytest.raises(BakebookError, match="remove `FilesSpace`"):
        type("MyBakebook", bases, {})()


@pytest.mark.parametrize("hook", ["get_init_steps", "model_post_init"])
def test_a_hook_overridden_without_super_keeps_the_load_checks(hook: str) -> None:
    override = vars(OwnInitSteps if hook == "get_init_steps" else OwnPostInit)[hook]
    with pytest.raises(BakebookError, match="remove `FilesSpace`"):
        type("MyBakebook", (FilesSpace,), {hook: override})()
