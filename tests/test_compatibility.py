from dataclasses import replace

from keystone_extensions.compatibility import Evidence, Release, update_blockers

CORE = Release("0.1.14", "a" * 40)
EXT = Release("0.1.0", "b" * 40)
PASS = Evidence(CORE, EXT, True, True, True)


def test_exact_pair():
    assert not update_blockers(CORE, EXT, PASS, backup_verified=True, approved=True)


def test_unknown_pair():
    assert "uncertified_release_pair" in update_blockers(
        replace(CORE, commit="c" * 40), EXT, PASS
    )


def test_missing_evidence():
    assert "uncertified_release_pair" in update_blockers(CORE, EXT, None)


def test_all_gates():
    assert set(update_blockers(CORE, EXT, Evidence(CORE, EXT, False, False, False))) == {
        "regression_required", "rollback_test_required", "services_test_required",
        "backup_required", "approval_required",
    }


def test_invalid_commit():
    assert "invalid_release_identity" in update_blockers(
        replace(CORE, commit="main"), EXT, PASS
    )


def test_extension_change():
    assert "uncertified_release_pair" in update_blockers(
        CORE, replace(EXT, commit="d" * 40), PASS
    )
