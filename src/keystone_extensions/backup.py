"""Conservative backup evidence policy; does not execute privileged commands."""
from dataclasses import dataclass
from datetime import datetime, timedelta


@dataclass(frozen=True)
class BackupEvidence:
    archive_id: str
    guest_id: int
    created_at: datetime
    integrity_passed: bool
    required_paths_present: bool
    restore_test_passed: bool


def backup_blockers(evidence: BackupEvidence, *, guest_id: int,
                    now: datetime, max_age: timedelta = timedelta(hours=24)) -> tuple[str, ...]:
    blockers = []
    if not evidence.archive_id or evidence.guest_id != guest_id:
        blockers.append("backup_identity_mismatch")
    if now.utcoffset() is None or evidence.created_at.utcoffset() is None:
        blockers.append("timezone_required")
    elif not timedelta(0) <= now - evidence.created_at <= max_age:
        blockers.append("backup_age_invalid")
    if evidence.integrity_passed is not True:
        blockers.append("integrity_required")
    if evidence.required_paths_present is not True:
        blockers.append("required_paths_missing")
    if evidence.restore_test_passed is not True:
        blockers.append("restore_test_required")
    return tuple(blockers)
