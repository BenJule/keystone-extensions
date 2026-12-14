import json

import pytest

from keystone_extensions.releases import MAX_BYTES, parse_release


def payload(**changes):
    return json.dumps({"tag_name": "v1.2.3", "draft": False,
                       "prerelease": False, **changes}).encode()


def test_stable():
    result = parse_release(payload())
    assert result["tag"] == "v1.2.3"
    assert result["installation_allowed"] is False
    assert result["commit_verified"] is False


@pytest.mark.parametrize("changes", [
    {"draft": True}, {"prerelease": True}, {"tag_name": ""},
    {"tag_name": None}, {"draft": None},
])
def test_reject(changes):
    with pytest.raises(ValueError):
        parse_release(payload(**changes))


def test_size():
    with pytest.raises(ValueError):
        parse_release(b"x" * (MAX_BYTES + 1))
