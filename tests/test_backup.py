from dataclasses import replace
from datetime import UTC, datetime, timedelta

from keystone_extensions.backup import BackupEvidence, backup_blockers

NOW = datetime(2026, 12, 14, tzinfo=UTC)
GOOD = BackupEvidence("synthetic-backup", 123, NOW, True, True, True)


def test_valid_backup():
    assert not backup_blockers(GOOD, guest_id=123, now=NOW)


def test_wrong_guest():
    assert "backup_identity_mismatch" in backup_blockers(GOOD, guest_id=124, now=NOW)


def test_stale_backup():
    assert "backup_age_invalid" in backup_blockers(
        GOOD, guest_id=123, now=NOW + timedelta(days=2)
    )


def test_future_backup():
    assert "backup_age_invalid" in backup_blockers(
        GOOD, guest_id=123, now=NOW - timedelta(seconds=1)
    )


def test_unverified_backup():
    bad = replace(GOOD, integrity_passed=False, required_paths_present=False,
                  restore_test_passed=False)
    assert set(backup_blockers(bad, guest_id=123, now=NOW)) == {
        "integrity_required", "required_paths_missing", "restore_test_required"
    }


def test_naive_timestamp():
    assert "timezone_required" in backup_blockers(
        GOOD, guest_id=123, now=NOW.replace(tzinfo=None)
    )
