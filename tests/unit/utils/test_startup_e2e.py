import io
import json
import urllib.error
from collections.abc import Callable, Iterator
from pathlib import Path
from unittest.mock import patch

import pytest

from tests.utils import startup_e2e
from tests.utils.startup_e2e import download_last_release_wheel, wheel_version


def _fake_pypi(published: set[str], error_code: int = 404) -> tuple[Callable, list[str]]:
    requested: list[str] = []

    def urlopen(url: str) -> io.BytesIO:
        requested.append(url)
        version = url.split("/")[-2]
        if version not in published:
            raise urllib.error.HTTPError(url, error_code, "error", None, None)  # ty: ignore[invalid-argument-type]
        filename = f"bakefile-{version}-py3-none-any.whl"
        files = [{"packagetype": "bdist_wheel", "filename": filename, "url": "", "digests": {}}]
        return io.BytesIO(json.dumps({"urls": files}).encode())

    return urlopen, requested


@pytest.fixture
def tags() -> Iterator[None]:
    with patch.object(startup_e2e, "release_versions", return_value=["0.0.97", "0.0.96"]):
        yield


@pytest.mark.usefixtures("tags")
def test_a_tag_not_on_pypi_yet_falls_back_to_the_older_release(tmp_path: Path) -> None:
    urlopen, requested = _fake_pypi({"0.0.96"})
    # already downloaded, so the fake never serves wheel bytes
    (tmp_path / "bakefile-0.0.96-py3-none-any.whl").touch()

    with patch("urllib.request.urlopen", urlopen):
        wheel = download_last_release_wheel(tmp_path)

    assert wheel_version(wheel) == "0.0.96"
    assert [url.split("/")[-2] for url in requested] == ["0.0.97", "0.0.96"]


@pytest.mark.usefixtures("tags")
def test_an_error_other_than_404_fails_loudly(tmp_path: Path) -> None:
    urlopen, _ = _fake_pypi({"0.0.96"}, error_code=503)

    with patch("urllib.request.urlopen", urlopen), pytest.raises(urllib.error.HTTPError):
        download_last_release_wheel(tmp_path)
