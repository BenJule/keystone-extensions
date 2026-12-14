from dataclasses import replace
from datetime import UTC, datetime

from keystone_extensions.backup import BackupEvidence
from keystone_extensions.compatibility import Evidence, Release
from keystone_extensions.orchestrator import assess_update
from keystone_extensions.rollback import RollbackEvidence

NOW = datetime(2026, 12, 14, tzinfo=UTC)
CORE = Release("1", "a" * 40)
EXT = Release("1", "b" * 40)
COMPAT = Evidence(CORE, EXT, True, True, True)
BACKUP = BackupEvidence("archive", 123, NOW, True, True, True)
ROLLBACK = RollbackEvidence("archive", True, True, True, True, True)


def assess(backup=BACKUP, rollback=ROLLBACK, trust=True, approved=True):
    return assess_update(CORE, EXT, COMPAT, backup, rollback, guest_id=123,
                         now=NOW, release_trust_verified=trust, approved=approved)


def test_ready_never_installs():
    assert assess() == {"status": "EVIDENCE_READY", "blockers": [],
                        "installation_allowed": False}


def test_mismatched_archive():
    assert "rollback_archive_mismatch" in assess(
        rollback=replace(ROLLBACK, backup_id="other"))["blockers"]


def test_restore_required():
    assert assess(backup=replace(BACKUP, restore_test_passed=False))["status"] == "BLOCKED"


def test_trust_required():
    assert "release_trust_required" in assess(trust=False)["blockers"]


def test_approval_required():
    assert "approval_required" in assess(approved=False)["blockers"]
