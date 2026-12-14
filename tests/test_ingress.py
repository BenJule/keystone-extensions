from __future__ import annotations

import json
import socket
import sqlite3
import threading
import time
import urllib.error
import urllib.request

import pytest

from keystone_extensions.ingress import (
    MAX_BODY_BYTES,
    EventStore,
    IngressServer,
    Metrics,
    PayloadError,
    Settings,
    normalise_event,
)

TOKEN = "t" * 48
NOW_MS = int(time.time() * 1000)


def payload(**updates):
    value = {
        "source": "keystone",
        "timestamp": NOW_MS,
        "eventTimestampMs": NOW_MS - 1000,
        "cameraId": "synthetic-camera-001",
        "cameraName": "Synthetic Front Door",
        "eventId": "synthetic-event-001",
        "description": "Alice is carrying a parcel. PRIVATE_DESCRIPTION_MARKER",
        "tags": ["person", "package"],
        "attributes": {"clothing": "blue jacket"},
        "identities": [{"name": "Alice", "source": "face", "similarity": 0.99}],
        "people": ["Alice"],
        "thumbnail": "data:image/jpeg;base64,PRIVATE_THUMBNAIL_MARKER",
        "futureUpstreamField": "ignored",
    }
    value.update(updates)
    return value


def encode(value) -> bytes:
    return json.dumps(value, separators=(",", ":")).encode()


def test_normalise_event_accepts_documented_event_and_strips_sensitive_fields():
    body = encode(payload())
    event = normalise_event(body, now_ms=NOW_MS)

    assert event["source"] == "keystone"
    assert event["camera_id"] == "synthetic-camera-001"
    assert event["event_id"] == "synthetic-event-001"
    assert event["timestamp_ms"] == NOW_MS
    assert event["event_timestamp_ms"] == NOW_MS - 1000
    assert event["tags_json"] == '["package","person"]'
    assert event["body_bytes"] == len(body)
    assert "description" not in event
    assert "cameraName" not in event
    assert "identities" not in event
    assert "people" not in event
    assert "thumbnail" not in event
    assert "attributes" not in event
    assert "futureUpstreamField" not in event


def test_event_timestamp_defaults_when_field_is_absent():
    event_payload = payload()
    del event_payload["eventTimestampMs"]
    event = normalise_event(encode(event_payload), now_ms=NOW_MS)
    assert event["event_timestamp_ms"] == NOW_MS


def test_explicit_null_event_timestamp_is_rejected():
    with pytest.raises(PayloadError):
        normalise_event(encode(payload(eventTimestampMs=None)), now_ms=NOW_MS)


def test_extremely_nested_json_is_rejected():
    with pytest.raises(PayloadError):
        normalise_event(b"[" * 2000 + b"0" + b"]" * 2000, now_ms=NOW_MS)


@pytest.mark.parametrize(
    "updates",
    [
        {"source": "other"},
        {"cameraId": ""},
        {"cameraId": 123},
        {"eventId": ""},
        {"eventId": "x" * 129},
        {"timestamp": True},
        {"timestamp": 1_765_200_000},
        {"eventTimestampMs": "1765200000000"},
        {"tags": "person"},
        {"tags": ["person", "x" * 41]},
        {"tags": ["bad tag with spaces"]},
    ],
)
def test_invalid_fields_are_rejected(updates):
    with pytest.raises(PayloadError):
        normalise_event(encode(payload(**updates)), now_ms=NOW_MS)


def test_duplicate_json_keys_are_rejected():
    raw = (
        '{"source":"keystone","source":"other","timestamp":'
        + str(NOW_MS)
        + ',"cameraId":"cam","eventId":"evt"}'
    ).encode()
    with pytest.raises(PayloadError, match="Duplicate"):
        normalise_event(raw, now_ms=NOW_MS)


def test_invalid_utf8_and_non_object_json_are_rejected():
    with pytest.raises(PayloadError):
        normalise_event(b"\xff", now_ms=NOW_MS)
    with pytest.raises(PayloadError):
        normalise_event(b"[]", now_ms=NOW_MS)
    with pytest.raises(PayloadError):
        normalise_event(b'{"timestamp":' + b"9" * 5000 + b"}", now_ms=NOW_MS)


def test_payload_size_limit_is_enforced():
    with pytest.raises(PayloadError):
        normalise_event(b" " * (MAX_BODY_BYTES + 1), now_ms=NOW_MS)


def test_store_is_idempotent_and_does_not_store_sensitive_content(tmp_path):
    db_path = tmp_path / "events.sqlite3"
    store = EventStore(db_path)
    body = encode(payload())
    event = normalise_event(body, now_ms=NOW_MS)

    assert store.store(event, received_at=NOW_MS // 1000) == "accepted"
    assert store.store(event, received_at=NOW_MS // 1000 + 1) == "duplicate"
    assert store.count() == 1

    changed = normalise_event(encode(payload(description="changed")), now_ms=NOW_MS)
    assert store.store(changed, received_at=NOW_MS // 1000 + 2) == "duplicate_conflict"
    assert store.count() == 1

    with sqlite3.connect(db_path) as db:
        columns = {row[1] for row in db.execute("PRAGMA table_info(events)")}
        assert columns == {
            "id", "source", "camera_id", "event_id", "timestamp_ms",
            "event_timestamp_ms", "tags_json", "body_sha256", "body_bytes",
            "received_at",
        }
        row = db.execute("SELECT * FROM events").fetchone()
        stored = " ".join(str(value) for value in row)
        assert "PRIVATE_DESCRIPTION_MARKER" not in stored
        assert "PRIVATE_THUMBNAIL_MARKER" not in stored
        assert "Alice" not in stored
        assert "Synthetic Front Door" not in stored

    assert db_path.stat().st_mode & 0o077 == 0


def test_store_retention_and_row_limit(tmp_path, monkeypatch):
    import keystone_extensions.ingress as ingress

    monkeypatch.setattr(ingress, "MAX_DATABASE_ROWS", 2)
    store = EventStore(tmp_path / "events.sqlite3")
    for number in range(3):
        event = normalise_event(
            encode(payload(eventId=f"event-{number}", cameraId=f"camera-{number}")),
            now_ms=NOW_MS,
        )
        store.store(event, received_at=1000 + number)
    assert store.count() == 2

    expired = normalise_event(
        encode(payload(eventId="fresh", cameraId="fresh-camera")), now_ms=NOW_MS
    )
    store.store(expired, received_at=1000 + ingress.RETENTION_SECONDS + 100)
    with sqlite3.connect(store.path) as db:
        ids = {row[0] for row in db.execute("SELECT event_id FROM events")}
    assert ids == {"fresh"}


def request(server, method, path, body=None, headers=None):
    raw = body
    req = urllib.request.Request(
        f"http://127.0.0.1:{server.server_port}{path}",
        data=raw,
        method=method,
        headers=headers or {},
    )
    try:
        with urllib.request.urlopen(req, timeout=3) as response:
            return response.status, response.read()
    except urllib.error.HTTPError as error:
        return error.code, error.read()


@pytest.fixture
def http_server(tmp_path):
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
    settings = Settings(
        token=TOKEN,
        database=tmp_path / "http-events.sqlite3",
        host="127.0.0.1",
        port=port,
    )
    store = EventStore(settings.database)
    server = IngressServer(settings, store, Metrics())
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield server
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=3)


def auth_headers(content_type="application/json"):
    return {
        "Authorization": f"Bearer {TOKEN}",
        "Content-Type": content_type,
    }


def test_http_accepts_event_and_returns_202(http_server):
    status, body = request(
        http_server, "POST", "/v1/events", encode(payload()), auth_headers()
    )
    assert status == 202
    assert json.loads(body) == {"status": "accepted"}
    assert http_server.store.count() == 1


def test_http_duplicate_is_accepted_without_second_row(http_server):
    body = encode(payload())
    first = request(http_server, "POST", "/v1/events", body, auth_headers())
    second = request(http_server, "POST", "/v1/events", body, auth_headers())
    assert first[0] == second[0] == 202
    assert json.loads(second[1]) == {"status": "duplicate"}
    assert http_server.store.count() == 1


def test_http_requires_bearer_auth(http_server):
    status, body = request(
        http_server,
        "POST",
        "/v1/events",
        encode(payload()),
        {"Content-Type": "application/json"},
    )
    assert status == 401
    assert json.loads(body)["error"] == "unauthorized"
    assert http_server.store.count() == 0


def test_http_rejects_wrong_content_type(http_server):
    status, _ = request(
        http_server, "POST", "/v1/events", encode(payload()),
        auth_headers("text/plain"),
    )
    assert status == 415


def test_http_rejects_oversized_content_length(http_server):
    raw = b"x" * (MAX_BODY_BYTES + 1)
    status, body = request(
        http_server, "POST", "/v1/events", raw, auth_headers()
    )
    assert status == 413
    assert json.loads(body)["error"] == "payload_too_large"


def test_http_rejects_unknown_route_and_methods(http_server):
    status, _ = request(
        http_server, "POST", "/unknown", encode(payload()), auth_headers()
    )
    assert status == 404
    status, _ = request(http_server, "PUT", "/v1/events", encode(payload()), auth_headers())
    assert status == 405


def test_health_and_metrics_endpoints(http_server):
    status, body = request(http_server, "GET", "/healthz")
    assert status == 200 and json.loads(body) == {"ok": True}
    status, body = request(http_server, "GET", "/metrics")
    assert status == 200
    metrics = body.decode()
    assert "s3system_keystone_ingress_events_total" in metrics
    assert "camera-" not in metrics


def test_settings_refuse_non_loopback_and_short_secret(monkeypatch, tmp_path):
    monkeypatch.setenv("S3SYSTEM_KEYSTONE_INGRESS_TOKEN", "short")
    monkeypatch.setenv("S3SYSTEM_KEYSTONE_INGRESS_DB", str(tmp_path / "e.db"))
    with pytest.raises(RuntimeError, match="32 characters"):
        Settings.from_env()

    monkeypatch.setenv("S3SYSTEM_KEYSTONE_INGRESS_TOKEN", TOKEN)
    monkeypatch.setenv("S3SYSTEM_KEYSTONE_INGRESS_HOST", "0.0.0.0")
    with pytest.raises(RuntimeError, match="127.0.0.1"):
        Settings.from_env()


def test_event_store_refuses_newer_schema(tmp_path):
    db_path = tmp_path / "future.sqlite3"
    with sqlite3.connect(db_path) as db:
        db.execute("PRAGMA user_version=999")
    with pytest.raises(RuntimeError, match="newer than supported"):
        EventStore(db_path)


def test_settings_constructor_cannot_bypass_loopback_policy(tmp_path):
    with pytest.raises(RuntimeError, match="127.0.0.1"):
        Settings(token=TOKEN, database=tmp_path / "events.sqlite3", host="0.0.0.0")
