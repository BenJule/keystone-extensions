"""Read-only, fail-closed GitHub stable-release and tag-commit discovery."""
import json
import re
from urllib.error import HTTPError
from urllib.parse import quote
from urllib.request import Request, urlopen

REPOSITORIES = {"core": "seeARMS/keystone", "extensions": "BenJule/keystone-extensions"}
MAX_BYTES = 1024 * 1024
_SHA = re.compile(r"^[0-9a-f]{40}$")
_MAX_TAG_DEPTH = 5


def _github_json(url: str) -> dict:
    request = Request(
        url,
        headers={"Accept": "application/vnd.github+json",
                 "User-Agent": "keystone-extensions"},
    )
    with urlopen(request, timeout=10) as response:
        raw = response.read(MAX_BYTES + 1)
    if len(raw) > MAX_BYTES:
        raise ValueError("GitHub response too large")
    data = json.loads(raw)
    if not isinstance(data, dict):
        raise ValueError("invalid GitHub response")
    return data


def parse_release(raw: bytes) -> dict:
    if len(raw) > MAX_BYTES:
        raise ValueError("release response too large")
    data = json.loads(raw)
    if not isinstance(data, dict):
        raise ValueError("invalid release response")
    if data.get("draft") is not False or data.get("prerelease") is not False:
        raise ValueError("not a stable release")
    tag = data.get("tag_name")
    if not isinstance(tag, str) or not tag or len(tag) > 128:
        raise ValueError("invalid release tag")
    assets = data.get("assets", [])
    if not isinstance(assets, list):
        raise ValueError("invalid release assets")
    clean_assets = []
    for asset in assets:
        if not isinstance(asset, dict):
            raise ValueError("invalid release asset entry")
        clean_assets.append({"name": asset.get("name"), "size": asset.get("size"),
                             "digest": asset.get("digest")})
    return {"tag": tag, "published_at": data.get("published_at"),
            "immutable": data.get("immutable") is True,
            "target_commitish": data.get("target_commitish"),
            "assets": clean_assets,
            "commit_resolved": False, "commit_sha": None,
            "tag_signature_verified": None, "tag_signature_reason": "not_checked",
            "installation_allowed": False}


def resolve_tag(repo: str, tag: str, *, fetch_json=_github_json) -> dict:
    """Resolve tag objects and report GitHub's tag-signature verification separately."""
    if repo not in REPOSITORIES.values():
        raise ValueError("repository not allowlisted")
    if not isinstance(tag, str) or not tag or len(tag) > 128:
        raise ValueError("invalid tag")
    url = f"https://api.github.com/repos/{repo}/git/ref/tags/{quote(tag, safe='')}"
    ref = fetch_json(url)
    obj = ref.get("object")
    seen = set()
    signature_verified = None
    signature_reason = "lightweight_tag_no_signature"
    for _ in range(_MAX_TAG_DEPTH):
        if not isinstance(obj, dict):
            raise ValueError("missing tag object")
        sha, kind = obj.get("sha"), obj.get("type")
        if not isinstance(sha, str) or not _SHA.fullmatch(sha) or sha in seen:
            raise ValueError("invalid or cyclic Git object")
        seen.add(sha)
        if kind == "commit":
            commit_data = fetch_json(
                f"https://api.github.com/repos/{repo}/git/commits/{sha}"
            )
            if commit_data.get("sha") != sha:
                raise ValueError("commit response SHA mismatch")
            verification = commit_data.get("verification")
            if isinstance(verification, dict):
                commit_signature_verified = verification.get("verified") is True
                commit_signature_reason = str(
                    verification.get("reason") or "unknown"
                )[:128]
            else:
                commit_signature_verified = False
                commit_signature_reason = "verification_metadata_missing"
            return {"commit_sha": sha, "commit_resolved": True,
                    "tag_signature_verified": signature_verified,
                    "tag_signature_reason": signature_reason,
                    "commit_signature_verified": commit_signature_verified,
                    "commit_signature_reason": commit_signature_reason}
        if kind != "tag":
            raise ValueError("release tag does not resolve to a commit")
        tag_data = fetch_json(f"https://api.github.com/repos/{repo}/git/tags/{sha}")
        verification = tag_data.get("verification")
        if isinstance(verification, dict):
            signature_verified = verification.get("verified") is True
            signature_reason = str(verification.get("reason") or "unknown")[:128]
        else:
            signature_verified = False
            signature_reason = "verification_metadata_missing"
        obj = tag_data.get("object")
    raise ValueError("annotated tag nesting limit exceeded")


def resolve_tag_commit(repo: str, tag: str, *, fetch_json=_github_json) -> str:
    """Compatibility wrapper returning only the full commit hash."""
    return resolve_tag(repo, tag, fetch_json=fetch_json)["commit_sha"]


def compare_installed_commit(release: dict, installed_commit: str, *,
                             working_tree_clean: bool = False) -> dict:
    """Report exact commit equality; deliberately never authorizes installation."""
    expected = release.get("commit_sha")
    valid = isinstance(expected, str) and _SHA.fullmatch(expected)
    actual_ok = isinstance(installed_commit, str) and _SHA.fullmatch(installed_commit)
    matched = bool(valid and actual_ok and expected == installed_commit)
    return {"installed_commit": installed_commit if actual_ok else None,
            "commit_matches_release": matched,
            "working_tree_clean": working_tree_clean is True,
            "tracked_worktree_matches_release": matched and working_tree_clean is True,
            "installation_allowed": False}


def discover(component: str, *, fetch_json=_github_json) -> dict:
    if component not in REPOSITORIES:
        raise ValueError("unknown component")
    repo = REPOSITORIES[component]
    try:
        data = fetch_json(f"https://api.github.com/repos/{repo}/releases/latest")
    except HTTPError as exc:
        if exc.code == 404:
            return {"status": "NO_STABLE_RELEASE", "repository": repo,
                    "tag": None, "commit_sha": None, "commit_resolved": False,
                    "tag_signature_verified": None, "tag_signature_reason": "no_release",
                    "commit_signature_verified": None, "commit_signature_reason": "no_release",
                    "immutable": False, "assets": [], "installation_allowed": False}
        raise
    result = parse_release(json.dumps(data).encode())
    result["status"] = "STABLE_RELEASE_FOUND"
    result["repository"] = repo
    resolved = resolve_tag(repo, result["tag"], fetch_json=fetch_json)
    result.update(resolved)
    result["installation_allowed"] = False
    return result
