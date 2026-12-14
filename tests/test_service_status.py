from keystone_extensions.service_status import service_status


def test_ready_is_read_only():
    result = service_status({"status": "EVIDENCE_READY", "blockers": []})
    assert result["status"] == "evidence_ready"
    assert result["installation_allowed"] is False
    assert result["read_only"] is True


def test_missing_evidence_blocks():
    assert service_status({})["status"] == "blocked"


def test_private_fields_not_exported():
    result = service_status({"status": "BLOCKED", "secret": "private", "blockers": ["private"]})
    assert "private" not in str(result)


def test_conflicting_evidence_blocks():
    result = service_status({"status": "EVIDENCE_READY", "blockers": ["error"]})
    assert result["status"] == "blocked"
