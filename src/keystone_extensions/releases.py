"""Read-only discovery of stable GitHub releases from fixed repositories."""
import json
from urllib.request import Request, urlopen

REPOSITORIES = {"core": "seeARMS/keystone", "extensions": "BenJule/keystone-extensions"}
MAX_BYTES = 1024 * 1024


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
    return {"tag": tag, "published_at": data.get("published_at"),
            "commit_verified": False, "installation_allowed": False}


def discover(component: str) -> dict:
    repo = REPOSITORIES[component]
    request = Request(
        f"https://api.github.com/repos/{repo}/releases/latest",
        headers={"Accept": "application/vnd.github+json",
                 "User-Agent": "keystone-extensions"},
    )
    with urlopen(request, timeout=10) as response:
        return parse_release(response.read(MAX_BYTES + 1))
