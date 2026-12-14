from dataclasses import replace

import pytest

from keystone_extensions.rollback import RollbackEvidence, rollback_blockers

GOOD = RollbackEvidence("synthetic-archive", True, True, True, True, True)


def test_verified_rollback():
    assert rollback_blockers(GOOD) == ()


@pytest.mark.parametrize(("field", "reason"), [
    ("backup_verified", "backup_verification_required"),
    ("full_restore_tested", "full_restore_test_required"),
    ("network_isolation_verified", "network_isolation_required"),
    ("identity_preserved", "device_identity_required"),
    ("approved", "approval_required"),
])
def test_missing_gate(field, reason):
    assert rollback_blockers(replace(GOOD, **{field: False})) == (reason,)


def test_missing_archive():
    assert rollback_blockers(replace(GOOD, backup_id="")) == ("backup_identity_required",)
