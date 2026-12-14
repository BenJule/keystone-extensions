"""Public-safe service status projection; no privileged actions."""


def service_status(decision: dict) -> dict:
    ready = decision.get("status") == "EVIDENCE_READY" and decision.get("blockers") == []
    return {
        "schema_version": 1,
        "id": "keystone-update-manager",
        "name": "Keystone Update Manager",
        "status": "evidence_ready" if ready else "blocked",
        "installation_allowed": False,
        "read_only": True,
    }
