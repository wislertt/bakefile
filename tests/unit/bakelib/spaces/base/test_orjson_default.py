from pathlib import Path

import pytest

from bakelib.spaces.base._tools import orjson_default


class TestOrjsonDefault:
    def test_converts_path_to_string(self) -> None:
        path = Path("/some/path")
        result = orjson_default(path)
        assert result == str(path)

    def test_converts_set_to_list(self) -> None:
        result = orjson_default({1, 2, 3})
        assert isinstance(result, list)
        assert set(result) == {1, 2, 3}

    def test_raises_typeerror_for_unsupported_type(self) -> None:
        with pytest.raises(TypeError):
            orjson_default("unsupported")
