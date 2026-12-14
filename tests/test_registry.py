import pytest

from keystone_extensions.registry import registry_snapshot
from keystone_extensions.service_status import service_status


def test_update_manager_registered():
    result = registry_snapshot([service_status({})])
    assert result["services"][0]["id"] == "keystone-update-manager"
    assert result["services"][0]["status"] == "blocked"


def test_private_fields_omitted():
    result = registry_snapshot([
        {"id": "fauna", "name": "FAUNA", "status": "healthy", "secret": "private"}
    ])
    assert "private" not in str(result)


def test_duplicate_rejected():
    service = service_status({})
    with pytest.raises(ValueError):
        registry_snapshot([service, service])


def test_capacity_rejected():
    with pytest.raises(ValueError):
        registry_snapshot([{}] * 65)


@pytest.mark.parametrize("field,value", [
    ("id", "../bad"), ("name", ""), ("status", "unknown"), ("status", []),
])
def test_invalid_fields(field, value):
    service = service_status({})
    service[field] = value
    with pytest.raises(ValueError):
        registry_snapshot([service])
