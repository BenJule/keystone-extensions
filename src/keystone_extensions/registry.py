"""Bounded, read-only extension registry with explicit public fields."""
import re

_ID = re.compile(r"[a-z][a-z0-9-]{0,63}")
_STATES = frozenset({"blocked", "evidence_ready", "healthy", "degraded", "unavailable"})


def registry_snapshot(services: list[dict]) -> dict:
    if len(services) > 64:
        raise ValueError("registry capacity")
    entries = []
    seen = set()
    for service in services:
        ident = service.get("id")
        name = service.get("name")
        state = service.get("status")
        if not isinstance(ident, str) or not _ID.fullmatch(ident) or ident in seen:
            raise ValueError("invalid or duplicate service id")
        if not isinstance(name, str) or not name.strip() or len(name) > 100:
            raise ValueError("invalid service name")
        if not isinstance(state, str) or state not in _STATES:
            raise ValueError("invalid service status")
        seen.add(ident)
        entries.append({"id": ident, "name": name, "status": state, "read_only": True})
    return {"schema_version": 1, "services": sorted(entries, key=lambda x: x["id"])}
