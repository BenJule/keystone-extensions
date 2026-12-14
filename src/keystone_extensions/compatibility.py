"""Fail-closed, exact-release compatibility decisions; never installs updates."""
import re
from dataclasses import dataclass

_SHA = re.compile(r"[0-9a-f]{40}")


@dataclass(frozen=True)
class Release:
    version: str
    commit: str


@dataclass(frozen=True)
class Evidence:
    core: Release
    extensions: Release
    regression_passed: bool
    rollback_tested: bool
    services_verified: bool


def update_blockers(core: Release, extensions: Release, evidence: Evidence | None,
                    *, backup_verified: bool = False,
                    approved: bool = False) -> tuple[str, ...]:
    """Evaluate trusted local evidence for the exact proposed release pair."""
    blockers = []
    for release in (core, extensions):
        if not release.version or not _SHA.fullmatch(release.commit):
            blockers.append("invalid_release_identity")
    if evidence is None or evidence.core != core or evidence.extensions != extensions:
        blockers.append("uncertified_release_pair")
    else:
        for value, reason in (
            (evidence.regression_passed, "regression_required"),
            (evidence.rollback_tested, "rollback_test_required"),
            (evidence.services_verified, "services_test_required"),
        ):
            if value is not True:
                blockers.append(reason)
    if backup_verified is not True:
        blockers.append("backup_required")
    if approved is not True:
        blockers.append("approval_required")
    return tuple(blockers)
