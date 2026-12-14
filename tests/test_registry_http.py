import json
from threading import Thread
from urllib.error import HTTPError
from urllib.request import Request, urlopen

import pytest

from keystone_extensions.registry_http import PATH, create_server


@pytest.fixture
def endpoint():
    with create_server(lambda: [
        {"id": "fauna", "name": "FAUNA", "status": "healthy", "secret": "private"}
    ]) as server:
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            assert server.server_address[0] == "127.0.0.1"
            yield f"http://127.0.0.1:{server.server_port}"
        finally:
            server.shutdown()
            thread.join()


def test_registry_get(endpoint):
    with urlopen(endpoint + PATH, timeout=2) as response:
        assert response.headers["Cache-Control"] == "no-store"
        data = json.load(response)
    assert data["services"][0]["id"] == "fauna"
    assert "private" not in str(data)


def test_unknown_path(endpoint):
    with pytest.raises(HTTPError) as error:
        urlopen(endpoint + "/unknown", timeout=2)
    assert error.value.code == 404


def test_write_rejected(endpoint):
    with pytest.raises(HTTPError) as error:
        urlopen(Request(endpoint + PATH, method="POST"), timeout=2)
    assert error.value.code == 501
