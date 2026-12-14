"""Fail-closed rollback policy, without privileged execution."""
from dataclasses import dataclass


@dataclass(frozen=True)
class RollbackEvidence:
    backup_id: str
    backup_verified: bool
    full_restore_tested: bool
    network_isolation_verified: bool
    identity_preserved: bool
    approved: bool


def rollback_blockers(evidence: RollbackEvidence) -> tuple[str, ...]:
    blockers = []
    if not evidence.backup_id:
        blockers.append("backup_identity_required")
    for value, reason in (
        (evidence.backup_verified, "backup_verification_required"),
        (evidence.full_restore_tested, "full_restore_test_required"),
        (evidence.network_isolation_verified, "network_isolation_required"),
        (evidence.identity_preserved, "device_identity_required"),
        (evidence.approved, "approval_required"),
    ):
        if value is not True:
            blockers.append(reason)
    return tuple(blockers)
