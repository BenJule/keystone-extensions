"""Combine trusted evidence into a read-only update decision."""
from datetime import datetime

from .backup import BackupEvidence, backup_blockers
from .compatibility import Evidence, Release, update_blockers
from .rollback import RollbackEvidence, rollback_blockers


def assess_update(
    core: Release, extensions: Release, compatibility: Evidence | None,
    backup: BackupEvidence, rollback: RollbackEvidence, *,
    guest_id: int, now: datetime, release_trust_verified: bool = False,
    approved: bool = False,
) -> dict:
    blockers = list(backup_blockers(backup, guest_id=guest_id, now=now))
    blockers.extend(rollback_blockers(rollback))
    if backup.archive_id != rollback.backup_id:
        blockers.append("rollback_archive_mismatch")
    if release_trust_verified is not True:
        blockers.append("release_trust_required")
    blockers.extend(update_blockers(
        core, extensions, compatibility,
        backup_verified=not backup_blockers(backup, guest_id=guest_id, now=now),
        approved=approved,
    ))
    return {
        "status": "BLOCKED" if blockers else "EVIDENCE_READY",
        "blockers": list(dict.fromkeys(blockers)),
        "installation_allowed": False,
    }
