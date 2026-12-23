import socket
import urllib.request

import pytest

# reserved for documentation, so it never answers
OUTSIDE = "192.0.2.1"


def test_a_connection_beyond_loopback_is_refused_and_recorded(no_network: list[str]) -> None:
    with socket.socket() as sock, pytest.raises(AssertionError, match=OUTSIDE):
        sock.connect((OUTSIDE, 443))
    with socket.socket() as sock, pytest.raises(AssertionError, match=OUTSIDE):
        sock.connect_ex((OUTSIDE, 443))

    # the guard fails the test at teardown while the record holds an address
    assert no_network == [OUTSIDE, OUTSIDE]
    no_network.clear()


def test_a_url_fetch_is_refused_before_its_name_is_looked_up(no_network: list[str]) -> None:
    with pytest.raises(AssertionError, match=r"pypi\.org"):
        urllib.request.urlopen("https://pypi.org/simple/", timeout=5)

    assert no_network == ["pypi.org"]
    no_network.clear()


@pytest.mark.parametrize("host", ["127.0.0.1", "localhost"])
def test_a_loopback_connection_works(host: str) -> None:
    with socket.create_server(("127.0.0.1", 0)) as server:
        port = server.getsockname()[1]
        with socket.create_connection((host, port), timeout=5) as client:
            assert client.getpeername() == ("127.0.0.1", port)
