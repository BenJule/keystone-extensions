from __future__ import annotations

import json
import sqlite3
import time

import pytest

from keystone_extensions.ingress import (
    OUTBOX_MAX_ATTEMPTS,
    EventStore,
    RelaySender,
    Settings,
    normalise_event,
)

NOW_MS = int(time.time() * 1000)


def make_event(event_id="outbox-event", camera_id="camera-outbox"):
    body = json.dumps(
        {
            "source": "keystone",
            "timestamp": NOW_MS,
            "cameraId": camera_id,
            "eventId": event_id,
            "cameraName": "must-not-be-persisted",
            "description": "must-not-be-persisted",
            "identities": [{"name": "private"}],
            "people": ["private"],
            "thumbnail": "private-image-data",
        },
        separators=(",", ":"),
    ).encode()
    return normalise_event(body, now_ms=NOW_MS)


def test_event_and_outbox_are_created_atomically(tmp_path):
    store = EventStore(tmp_path / "events.sqlite3")
    result = store.store(make_event(), received_at=10_000)
    assert result == "accepted"
    assert store.count() == 1
    assert store.outbox_counts() == {"pending": 1}

    with sqlite3.connect(store.path) as db:
        event_count = db.execute("SELECT COUNT(*) FROM events").fetchone()[0]
        outbox_count = db.execute("SELECT COUNT(*) FROM outbox").fetchone()[0]
        schema_version = db.execute("PRAGMA user_version").fetchone()[0]
    assert event_count == outbox_count == 1
    assert schema_version == 2


def test_duplicate_event_does_not_create_another_outbox_item(tmp_path):
    store = EventStore(tmp_path / "events.sqlite3")
    event = make_event()
    assert store.store(event, received_at=10_000) == "accepted"
    assert store.store(event, received_at=10_001) == "duplicate"
    assert store.outbox_counts() == {"pending": 1}


def test_outbox_claim_complete_lifecycle(tmp_path):
    store = EventStore(tmp_path / "events.sqlite3")
    base = NOW_MS // 1000
    store.store(make_event(), received_at=base)
    item = store.claim_outbox(now=base)
    assert item is not None
    assert item["attempts"] == 1
    assert item["camera_id"] == "camera-outbox"
    assert store.outbox_counts() == {"inflight": 1}

    assert store.claim_outbox(now=base + 5) is None
    store.complete_outbox(item["outbox_id"], http_status=204)
    assert store.outbox_counts() == {"delivered": 1}


def test_outbox_releases_expired_lease_for_retry(tmp_path):
    store = EventStore(tmp_path / "events.sqlite3")
    base = NOW_MS // 1000
    store.store(make_event(), received_at=base)
    first = store.claim_outbox(now=base)
    assert first is not None
    assert store.claim_outbox(now=base + 9) is None
    second = store.claim_outbox(now=base + 11)
    assert second is not None
    assert second["outbox_id"] == first["outbox_id"]
    assert second["attempts"] == 2


def test_outbox_backoff_and_dead_letter(tmp_path):
    store = EventStore(tmp_path / "events.sqlite3")
    base = NOW_MS // 1000
    store.store(make_event(), received_at=base)
    item = store.claim_outbox(now=base)
    assert item is not None
    store.fail_outbox(
        item["outbox_id"], item["attempts"], "ConnectionError", now=base
    )
    assert store.outbox_counts() == {"pending": 1}
    assert store.claim_outbox(now=base + 1) is None
    retry = store.claim_outbox(now=base + 2)
    assert retry is not None
    store.fail_outbox(
        retry["outbox_id"], OUTBOX_MAX_ATTEMPTS, "ConnectionError", now=base + 10
    )
    assert store.outbox_counts() == {"dead": 1}


def test_outbox_expires_old_event_before_relay_delivery(tmp_path):
    store = EventStore(tmp_path / "events.sqlite3")
    store.store(make_event(), received_at=10_000)
    item = store.claim_outbox(now=10_091)
    assert item == {"expired": True}
    assert store.outbox_counts() == {"expired": 1}


def test_old_schema_v1_is_migrated_forward(tmp_path):
    path = tmp_path / "v1.sqlite3"
    with sqlite3.connect(path) as db:
        db.execute(
            """
            CREATE TABLE events (
                id INTEGER PRIMARY KEY,
                source TEXT NOT NULL,
                camera_id TEXT NOT NULL,
                event_id TEXT NOT NULL,
                timestamp_ms INTEGER NOT NULL,
                event_timestamp_ms INTEGER NOT NULL,
                tags_json TEXT NOT NULL,
                body_sha256 TEXT NOT NULL,
                body_bytes INTEGER NOT NULL,
                received_at INTEGER NOT NULL,
                UNIQUE(source,camera_id,event_id)
            )
            """
        )
        db.execute("PRAGMA user_version=1")
    store = EventStore(path)
    with sqlite3.connect(path) as db:
        assert db.execute("PRAGMA user_version").fetchone()[0] == 2
        assert db.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name='outbox'"
        ).fetchone() is not None
    assert store.count() == 0


@pytest.mark.parametrize(
    "url,key",
    [
        ("https://127.0.0.1:18765/events", "a" * 64),
        ("http://example.test:18765/events", "a" * 64),
        ("http://127.0.0.1:18765/other", "a" * 64),
        ("http://127.0.0.1:1234/events", "a" * 64),
        ("http://127.0.0.1:18765/events", "not-a-key"),
    ],
)
def test_relay_sender_refuses_unapproved_targets(url, key):
    with pytest.raises(RuntimeError):
        RelaySender(url, key)


def test_settings_require_relay_url_and_key_as_pair(tmp_path):
    with pytest.raises(RuntimeError, match="configured together"):
        Settings(
            token="t" * 48,
            database=tmp_path / "events.sqlite3",
            relay_url="http://127.0.0.1:18765/events",
        )


def test_relay_sender_sends_only_fixed_identity_free_loopback_payload(monkeypatch):
    from keystone_extensions import ingress

    captured = {}

    class FakeResponse:
        status = 204

        def read(self, _limit):
            return b""

    class FakeConnection:
        def __init__(self, host, port, timeout):
            captured["host"] = host
            captured["port"] = port
            captured["timeout"] = timeout

        def request(self, method, path, body, headers):
            captured["method"] = method
            captured["path"] = path
            captured["payload"] = json.loads(body)
            captured["headers"] = headers

        def getresponse(self):
            return FakeResponse()

        def close(self):
            captured["closed"] = True

    monkeypatch.setattr(ingress.http.client, "HTTPConnection", FakeConnection)
    sender = RelaySender("http://127.0.0.1:18765/events", "a" * 64)
    status = sender.send(
        {
            "camera_id": "synthetic-camera",
            "event_id": "synthetic-event",
            "timestamp_ms": NOW_MS,
        }
    )
    assert status == 204
    assert captured["host"] == "127.0.0.1"
    assert captured["port"] == 18765
    assert captured["timeout"] == 3.0
    assert captured["method"] == "POST"
    assert captured["path"] == "/events"
    assert captured["headers"]["X-Keystone-Local-Key"] == "a" * 64
    assert captured["payload"] == {
        "source": "keystone",
        "cameraId": "synthetic-camera",
        "eventId": "synthetic-event",
        "timestamp": NOW_MS,
        "description": "Keystone: identitätsfreies Diagnoseereignis.",
        "identities": [],
        "people": [],
    }
    encoded = json.dumps(captured["payload"])
    assert "private" not in encoded
    assert "thumbnail" not in encoded
    assert captured["closed"] is True


def test_outbox_dispatcher_delivers_with_fake_sender(tmp_path):
    import threading

    from keystone_extensions.ingress import Metrics, OutboxDispatcher

    store = EventStore(tmp_path / "events.sqlite3")
    store.store(make_event(), received_at=int(time.time()))
    stop = threading.Event()

    class FakeSender:
        def send(self, event):
            assert event["event_id"] == "outbox-event"
            stop.set()
            return 204

    metrics = Metrics()
    dispatcher = OutboxDispatcher(store, FakeSender(), metrics)
    dispatcher._stop_event = stop
    dispatcher.start()
    dispatcher.join(timeout=3)
    assert not dispatcher.is_alive()
    assert store.outbox_counts() == {"delivered": 1}
    rendered = metrics.render(store).decode()
    assert 's3system_keystone_ingress_events_total{result="outbox_delivered"} 1' in rendered


def test_outbox_expires_event_outside_relay_timestamp_window(tmp_path):
    store = EventStore(tmp_path / "events.sqlite3")
    received = NOW_MS // 1000
    store.store(make_event(), received_at=received)
    item = store.claim_outbox(now=received + 91)
    assert item == {"expired": True}
    assert store.outbox_counts() == {"expired": 1}


def test_outbox_expires_future_event_timestamp_before_relay(tmp_path):
    store = EventStore(tmp_path / "events.sqlite3")
    future = int(time.time() * 1000) + 60_000
    body = json.dumps({
        "source": "keystone",
        "timestamp": future,
        "cameraId": "future-camera",
        "eventId": "future-event"
    }).encode()
    event = normalise_event(body, now_ms=int(time.time() * 1000))
    now = int(time.time())
    store.store(event, received_at=now)
    item = store.claim_outbox(now=now)
    assert item == {"expired": True}
    assert store.outbox_counts() == {"expired": 1}


def test_relay_environment_configuration(monkeypatch, tmp_path):
    monkeypatch.setenv("S3SYSTEM_KEYSTONE_INGRESS_TOKEN", "t" * 48)
    monkeypatch.setenv("S3SYSTEM_KEYSTONE_INGRESS_DB", str(tmp_path / "events.db"))
    monkeypatch.setenv("S3SYSTEM_KEYSTONE_RELAY_URL", "http://127.0.0.1:18765/events")
    monkeypatch.setenv("S3SYSTEM_KEYSTONE_RELAY_KEY", "a" * 64)
    settings = Settings.from_env()
    assert settings.relay_url == "http://127.0.0.1:18765/events"
    assert settings.relay_key == "a" * 64
    monkeypatch.delenv("S3SYSTEM_KEYSTONE_RELAY_KEY")
    with pytest.raises(RuntimeError, match="configured together"):
        Settings.from_env()


def test_systemd_credentials(monkeypatch, tmp_path):
    monkeypatch.setenv("CREDENTIALS_DIRECTORY", str(tmp_path))
    monkeypatch.delenv("S3SYSTEM_KEYSTONE_INGRESS_TOKEN", raising=False)
    monkeypatch.delenv("S3SYSTEM_KEYSTONE_RELAY_KEY", raising=False)
    monkeypatch.delenv("S3SYSTEM_KEYSTONE_RELAY_URL", raising=False)
    with pytest.raises(RuntimeError, match="32 characters"):
        Settings.from_env()
    (tmp_path / "ingress-token").write_text("t" * 48 + "\n")
    assert Settings.from_env().token == "t" * 48
    (tmp_path / "relay-key").write_text("a" * 64)
    monkeypatch.setenv("S3SYSTEM_KEYSTONE_RELAY_URL", "http://127.0.0.1:18765/events")
    assert Settings.from_env().relay_key == "a" * 64
    monkeypatch.setenv("S3SYSTEM_KEYSTONE_INGRESS_TOKEN", "x" * 48)
    with pytest.raises(RuntimeError, match="forbidden"):
        Settings.from_env()
