import json

import pytest

from keystone_extensions.releases import MAX_BYTES, parse_release


def payload(**changes):
    return json.dumps({"tag_name": "v1.2.3", "draft": False,
                       "prerelease": False, **changes}).encode()


def test_stable():
    result = parse_release(payload())
    assert result["tag"] == "v1.2.3"
    assert result["installation_allowed"] is False
    assert result["commit_resolved"] is False


@pytest.mark.parametrize("changes", [
    {"draft": True}, {"prerelease": True}, {"tag_name": ""},
    {"tag_name": None}, {"draft": None},
])
def test_reject(changes):
    with pytest.raises(ValueError):
        parse_release(payload(**changes))


def test_size():
    with pytest.raises(ValueError):
        parse_release(b"x" * (MAX_BYTES + 1))


def test_resolve_lightweight_tag():
    from keystone_extensions.releases import resolve_tag, resolve_tag_commit
    commit = "a" * 40
    def fake(url):
        if "/git/commits/" in url:
            return {"sha": commit, "verification": {"verified": True, "reason": "valid"}}
        return {"object": {"sha": commit, "type": "commit"}}
    result = resolve_tag_commit("seeARMS/keystone", "v1.2.3", fetch_json=fake)
    detail = resolve_tag("seeARMS/keystone", "v1.2.3", fetch_json=fake)
    assert result == commit
    assert detail["tag_signature_verified"] is None


def test_resolve_annotated_tag():
    from keystone_extensions.releases import resolve_tag_commit
    tag_sha, commit = "b" * 40, "c" * 40
    responses = iter([
        {"object": {"sha": tag_sha, "type": "tag"}},
        {"object": {"sha": commit, "type": "commit"}},
        {"sha": commit, "verification": {"verified": True, "reason": "valid"}},
    ])
    assert resolve_tag_commit("seeARMS/keystone", "v1.2.3",
                              fetch_json=lambda _: next(responses)) == commit


@pytest.mark.parametrize("obj", [
    None, {"sha": "not-a-sha", "type": "commit"},
    {"sha": "a" * 40, "type": "tree"},
])
def test_reject_invalid_tag_object(obj):
    from keystone_extensions.releases import resolve_tag_commit
    with pytest.raises(ValueError):
        resolve_tag_commit("seeARMS/keystone", "v1.2.3",
                           fetch_json=lambda _: {"object": obj})


def test_reject_untrusted_repository():
    from keystone_extensions.releases import resolve_tag_commit
    with pytest.raises(ValueError):
        resolve_tag_commit("attacker/repo", "v1.2.3")


def test_compare_installed_commit_exactly():
    from keystone_extensions.releases import compare_installed_commit
    sha = "a" * 40
    assert compare_installed_commit({"commit_sha": sha}, sha)["commit_matches_release"]
    assert not compare_installed_commit({"commit_sha": sha}, "b" * 40)["commit_matches_release"]
    assert compare_installed_commit({"commit_sha": sha}, sha)["installation_allowed"] is False


def test_discover_resolves_tag():
    from keystone_extensions.releases import discover
    sha = "d" * 40
    def fake(url):
        if url.endswith("/releases/latest"):
            return {"tag_name": "v1.2.3", "draft": False, "prerelease": False}
        if "/git/commits/" in url:
            return {"sha": sha, "verification": {"verified": True, "reason": "valid"}}
        return {"object": {"sha": sha, "type": "commit"}}
    release = discover("core", fetch_json=fake)
    assert release["commit_sha"] == sha
    assert release["commit_resolved"] is True
    assert release["commit_signature_verified"] is True
    assert release["installation_allowed"] is False


def test_discover_no_stable_release():
    from urllib.error import HTTPError

    from keystone_extensions.releases import discover

    def missing(_):
        raise HTTPError("https://api.github.com/test", 404, "Not Found", {}, None)

    result = discover("extensions", fetch_json=missing)
    assert result["status"] == "NO_STABLE_RELEASE"
    assert result["tag"] is None
    assert result["installation_allowed"] is False


def test_discover_unknown_component():
    from keystone_extensions.releases import discover
    with pytest.raises(ValueError):
        discover("unknown")



def test_tag_signature_reported_separately():
    from keystone_extensions.releases import resolve_tag
    tag_sha, commit = "e" * 40, "f" * 40
    responses = iter([
        {"object": {"sha": tag_sha, "type": "tag"}},
        {"object": {"sha": commit, "type": "commit"},
         "verification": {"verified": False, "reason": "unsigned"}},
        {"sha": commit, "verification": {"verified": True, "reason": "valid"}},
    ])
    result = resolve_tag("seeARMS/keystone", "v1.2.3",
                         fetch_json=lambda _: next(responses))
    assert result["commit_resolved"] is True
    assert result["tag_signature_verified"] is False
    assert result["tag_signature_reason"] == "unsigned"
    assert result["commit_signature_verified"] is True


def test_commit_match_requires_clean_tree_for_source_tree_match():
    from keystone_extensions.releases import compare_installed_commit
    sha = "a" * 40
    release = {"commit_sha": sha}
    dirty = compare_installed_commit(release, sha, working_tree_clean=False)
    clean = compare_installed_commit(release, sha, working_tree_clean=True)
    assert dirty["commit_matches_release"] is True
    assert dirty["tracked_worktree_matches_release"] is False
    assert clean["tracked_worktree_matches_release"] is True


def test_parse_release_preserves_immutable_and_asset_digests():
    from keystone_extensions.releases import parse_release
    raw = json.dumps({
        "tag_name": "v1.2.3", "draft": False, "prerelease": False,
        "immutable": True, "assets": [{"name": "wheel.whl", "size": 123,
                                         "digest": "sha256:" + "a" * 64}],
    }).encode()
    result = parse_release(raw)
    assert result["immutable"] is True
    assert result["assets"][0]["digest"] == "sha256:" + "a" * 64



def test_reject_commit_response_sha_mismatch():
    from keystone_extensions.releases import resolve_tag
    commit = "1" * 40

    def fake(url):
        if "/git/commits/" in url:
            return {"sha": "2" * 40, "verification": {"verified": True}}
        return {"object": {"sha": commit, "type": "commit"}}

    with pytest.raises(ValueError, match="SHA mismatch"):
        resolve_tag("seeARMS/keystone", "v1.2.3", fetch_json=fake)


def test_commit_signature_unsigned_reported():
    from keystone_extensions.releases import resolve_tag
    commit = "3" * 40

    def fake(url):
        if "/git/commits/" in url:
            return {"sha": commit, "verification": {"verified": False, "reason": "unsigned"}}
        return {"object": {"sha": commit, "type": "commit"}}

    result = resolve_tag("seeARMS/keystone", "v1.2.3", fetch_json=fake)
    assert result["commit_signature_verified"] is False
    assert result["commit_signature_reason"] == "unsigned"
