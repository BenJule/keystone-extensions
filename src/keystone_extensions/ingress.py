"""Authenticated, privacy-minimising HTTP ingress for Keystone event webhooks.

This module deliberately stores only a minimal event envelope. It never stores
camera names, descriptions, attributes, identities, people, thumbnails or raw
request bodies.
"""
from __future__ import annotations

import hashlib
import hmac
import http.client
import json
import os
import re
import sqlite3
import threading
import time
from dataclasses import dataclass
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

MAX_BODY_BYTES = 64 * 1024
MAX_TAGS = 32
MAX_TAG_LENGTH = 40
MAX_EVENT_ID_LENGTH = 128
MAX_CAMERA_ID_LENGTH = 128
MAX_DATABASE_ROWS = 100_000
RETENTION_SECONDS = 30 * 24 * 60 * 60
MIN_TOKEN_LENGTH = 32
SCHEMA_VERSION = 2
OUTBOX_MAX_ATTEMPTS = 8
OUTBOX_LEASE_SECONDS = 10
OUTBOX_MAX_AGE_SECONDS = 90
OUTBOX_IDLE_SECONDS = 1.0
_TAG_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.:-]{0,39}$")


class PayloadError(ValueError):
    """The request body does not match the supported Keystone event contract."""


def _credential(name: str, legacy_env: str) -> str:
    directory = os.environ.get("CREDENTIALS_DIRECTORY")
    if directory is None:
        return os.environ.get(legacy_env, "")
    if not directory or not Path(directory).is_absolute():
        raise RuntimeError("Invalid credentials directory")
    if legacy_env in os.environ:
        raise RuntimeError("Legacy secret environment variable is forbidden in credential mode")
    try:
        with (Path(directory) / name).open("rb") as stream:
            raw = stream.read(4097)
    except FileNotFoundError:
        return ""
    except OSError:
        raise RuntimeError("Cannot read service credential") from None
    if len(raw) > 4096:
        raise RuntimeError("Service credential too large")
    try:
        value = raw.decode("ascii").rstrip("\r\n")
    except UnicodeError:
        raise RuntimeError("Invalid service credential encoding") from None
    if not value or any(not 33 <= ord(c) <= 126 for c in value):
        raise RuntimeError("Invalid service credential format")
    return value


@dataclass(frozen=True, slots=True)
class Settings:
    token: str
    database: Path
    host: str = "127.0.0.1"
    port: int = 18876
    relay_url: str | None = None
    relay_key: str | None = None

    def __post_init__(self) -> None:
        if len(self.token) < MIN_TOKEN_LENGTH:
            raise RuntimeError("Ingress token must contain at least 32 characters")
        if self.host != "127.0.0.1":
            raise RuntimeError("Ingress must bind to 127.0.0.1; other binds are refused")
        if isinstance(self.port, bool) or not 1024 <= self.port <= 65535:
            raise RuntimeError("Ingress port must be between 1024 and 65535")
        if bool(self.relay_url) != bool(self.relay_key):
            raise RuntimeError("Relay URL and relay key must be configured together")
        if self.relay_url:
            parsed = urlsplit(self.relay_url)
            if (
                parsed.scheme != "http"
                or parsed.hostname != "127.0.0.1"
                or parsed.port != 18765
                or parsed.path != "/events"
                or parsed.query
                or parsed.fragment
                or parsed.username
                or parsed.password
            ):
                raise RuntimeError("Relay target must be http://127.0.0.1:18765/events")
            if not re.fullmatch(r"[a-f0-9]{64}", self.relay_key or ""):
                raise RuntimeError("Relay key must be a separate 64-character lowercase hex key")

    @classmethod
    def from_env(cls) -> Settings:
        token = _credential("ingress-token", "S3SYSTEM_KEYSTONE_INGRESS_TOKEN")
        if len(token) < MIN_TOKEN_LENGTH:
            raise RuntimeError(
                "S3SYSTEM_KEYSTONE_INGRESS_TOKEN must contain at least 32 characters"
            )
        database = Path(
            os.environ.get(
                "S3SYSTEM_KEYSTONE_INGRESS_DB",
                "/var/lib/s3system-keystone-extensions/events.sqlite3",
            )
        )
        host = os.environ.get("S3SYSTEM_KEYSTONE_INGRESS_HOST", "127.0.0.1")
        if host != "127.0.0.1":
            raise RuntimeError("Ingress must bind to 127.0.0.1; other binds are refused")
        raw_port = os.environ.get("S3SYSTEM_KEYSTONE_INGRESS_PORT", "18876")
        try:
            port = int(raw_port)
        except ValueError as exc:
            raise RuntimeError("S3SYSTEM_KEYSTONE_INGRESS_PORT must be an integer") from exc
        if not 1024 <= port <= 65535:
            raise RuntimeError("Ingress port must be between 1024 and 65535")
        return cls(
            token=token,
            database=database,
            host=host,
            port=port,
            relay_url=os.environ.get("S3SYSTEM_KEYSTONE_RELAY_URL") or None,
            relay_key=_credential("relay-key", "S3SYSTEM_KEYSTONE_RELAY_KEY") or None,
        )


def _reject_constant(value: str) -> None:
    raise PayloadError(f"Invalid JSON constant: {value}")


def _unique_object(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in pairs:
        if key in result:
            raise PayloadError("Duplicate JSON object key")
        result[key] = value
    return result


def _safe_id(value: Any, field: str, maximum: int) -> str:
    if not isinstance(value, str):
        raise PayloadError(f"{field} must be a string")
    value = value.strip()
    if not value or len(value) > maximum or any(ord(c) < 32 for c in value):
        raise PayloadError(f"{field} is empty, too long or contains control characters")
    return value


def _epoch_ms(value: Any, field: str, now_ms: int) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise PayloadError(f"{field} must be an integer Unix timestamp in milliseconds")
    # 2000-01-01 through 24 hours in the future; also rejects seconds by accident.
    if value < 946684800000 or value > now_ms + 86_400_000:
        raise PayloadError(f"{field} is outside the accepted timestamp range")
    return value


def _safe_tags(value: Any) -> tuple[str, ...]:
    if value is None:
        return ()
    if not isinstance(value, list) or len(value) > MAX_TAGS:
        raise PayloadError("tags must be a bounded JSON array")
    result: list[str] = []
    for item in value:
        if not isinstance(item, str) or not _TAG_RE.fullmatch(item):
            raise PayloadError("tags contain an unsupported value")
        result.append(item)
    return tuple(sorted(set(result)))


def normalise_event(body: bytes, *, now_ms: int | None = None) -> dict[str, Any]:
    """Validate a documented Keystone webhook and produce a privacy-safe envelope."""
    if not body or len(body) > MAX_BODY_BYTES:
        raise PayloadError("Request body is empty or exceeds the size limit")
    try:
        payload = json.loads(
            body.decode("utf-8"),
            object_pairs_hook=_unique_object,
            parse_constant=_reject_constant,
        )
    except PayloadError:
        raise
    except (UnicodeDecodeError, json.JSONDecodeError, RecursionError, ValueError) as exc:
        raise PayloadError("Body must be valid UTF-8 JSON") from exc

    if not isinstance(payload, dict):
        raise PayloadError("Top-level JSON value must be an object")
    if payload.get("source") != "keystone":
        raise PayloadError("source must equal 'keystone'")

    now_ms = now_ms if now_ms is not None else int(time.time() * 1000)
    timestamp = _epoch_ms(payload.get("timestamp"), "timestamp", now_ms)
    event_timestamp = payload.get("eventTimestampMs", timestamp)
    event_timestamp = _epoch_ms(event_timestamp, "eventTimestampMs", now_ms)

    camera_id = _safe_id(payload.get("cameraId"), "cameraId", MAX_CAMERA_ID_LENGTH)
    event_id = _safe_id(payload.get("eventId"), "eventId", MAX_EVENT_ID_LENGTH)
    tags = _safe_tags(payload.get("tags", []))

    # Do not persist cameraName, description, attributes, identities, people,
    # thumbnail or any unknown/additive upstream fields. A digest allows
    # idempotency diagnostics without retaining the request body.
    return {
        "source": "keystone",
        "timestamp_ms": timestamp,
        "event_timestamp_ms": event_timestamp,
        "camera_id": camera_id,
        "event_id": event_id,
        "tags_json": json.dumps(tags, separators=(",", ":"), ensure_ascii=True),
        "body_sha256": hashlib.sha256(body).hexdigest(),
        "body_bytes": len(body),
    }


class EventStore:
    """Small SQLite event index with bounded retention and idempotent writes."""

    def __init__(self, path: Path):
        self.path = path
        self.path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        try:
            os.chmod(self.path.parent, 0o700)
        except OSError:
            pass
        self._lock = threading.Lock()
        self._initialise()

    def _connect(self) -> sqlite3.Connection:
        connection = sqlite3.connect(self.path, timeout=5.0)
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA busy_timeout=5000")
        connection.execute("PRAGMA foreign_keys=ON")
        connection.execute("PRAGMA synchronous=FULL")
        return connection

    def _initialise(self) -> None:
        with self._connect() as db:
            db.execute("PRAGMA journal_mode=WAL")
            version = db.execute("PRAGMA user_version").fetchone()[0]
            if version > SCHEMA_VERSION:
                raise RuntimeError(
                    f"Database schema {version} is newer than supported {SCHEMA_VERSION}"
                )
            if version == 0:
                db.execute(
                    """
                    CREATE TABLE events (
                        id INTEGER PRIMARY KEY,
                        source TEXT NOT NULL CHECK(source = 'keystone'),
                        camera_id TEXT NOT NULL,
                        event_id TEXT NOT NULL,
                        timestamp_ms INTEGER NOT NULL,
                        event_timestamp_ms INTEGER NOT NULL,
                        tags_json TEXT NOT NULL,
                        body_sha256 TEXT NOT NULL,
                        body_bytes INTEGER NOT NULL,
                        received_at INTEGER NOT NULL,
                        UNIQUE(source, camera_id, event_id)
                    )
                    """
                )
                db.execute("CREATE INDEX idx_events_received_at ON events(received_at)")
                version = 1
            if version == 1:
                db.execute(
                    """
                    CREATE TABLE outbox (
                        id INTEGER PRIMARY KEY,
                        event_row_id INTEGER NOT NULL UNIQUE
                            REFERENCES events(id) ON DELETE CASCADE,
                        status TEXT NOT NULL CHECK (
                            status IN ('pending','inflight','delivered','expired','dead')
                        ),
                        attempts INTEGER NOT NULL DEFAULT 0,
                        next_attempt_at INTEGER NOT NULL,
                        lease_until INTEGER NOT NULL DEFAULT 0,
                        created_at INTEGER NOT NULL,
                        delivered_at INTEGER,
                        last_http_status INTEGER,
                        last_error_class TEXT
                    )
                    """
                )
                db.execute(
                    "CREATE INDEX idx_outbox_due ON outbox(status,next_attempt_at,lease_until)"
                )
                db.execute("PRAGMA user_version=2")
            os.chmod(self.path, 0o600)
            # WAL/SHM are created lazily; enforce private permissions when present.
            for suffix in ("-wal", "-shm"):
                sidecar = Path(str(self.path) + suffix)
                if sidecar.exists():
                    os.chmod(sidecar, 0o600)

    def store(self, event: dict[str, Any], *, received_at: int | None = None) -> str:
        received_at = received_at if received_at is not None else int(time.time())
        with self._lock, self._connect() as db:
            db.execute("BEGIN IMMEDIATE")
            existing = db.execute(
                """
                SELECT body_sha256 FROM events
                WHERE source=? AND camera_id=? AND event_id=?
                """,
                (event["source"], event["camera_id"], event["event_id"]),
            ).fetchone()
            if existing is not None:
                db.commit()
                return "duplicate" if hmac.compare_digest(
                    existing["body_sha256"], event["body_sha256"]
                ) else "duplicate_conflict"

            inserted = db.execute(
                """
                INSERT INTO events (
                    source, camera_id, event_id, timestamp_ms, event_timestamp_ms,
                    tags_json, body_sha256, body_bytes, received_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    event["source"], event["camera_id"], event["event_id"],
                    event["timestamp_ms"], event["event_timestamp_ms"],
                    event["tags_json"], event["body_sha256"], event["body_bytes"],
                    received_at,
                ),
            )
            db.execute(
                """
                INSERT INTO outbox (event_row_id,status,attempts,next_attempt_at,created_at)
                VALUES (?,'pending',0,?,?)
                """,
                (inserted.lastrowid, received_at, received_at),
            )
            # Bound both age and row count. No payload/media is stored.
            db.execute(
                "DELETE FROM events WHERE received_at < ?",
                (received_at - RETENTION_SECONDS,),
            )
            db.execute(
                """
                DELETE FROM events WHERE id IN (
                    SELECT id FROM events ORDER BY received_at DESC, id DESC
                    LIMIT -1 OFFSET ?
                )
                """,
                (MAX_DATABASE_ROWS,),
            )
            db.commit()
            return "accepted"

    def claim_outbox(self, *, now: int | None = None) -> dict[str, Any] | None:
        now = now if now is not None else int(time.time())
        with self._lock, self._connect() as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute(
                """
                SELECT o.id AS outbox_id,o.event_row_id,o.attempts,o.created_at,
                       e.camera_id,e.event_id,e.timestamp_ms
                FROM outbox o JOIN events e ON e.id=o.event_row_id
                WHERE (
                    (o.status='pending' AND o.next_attempt_at<=?)
                    OR (o.status='inflight' AND o.lease_until<=?)
                )
                ORDER BY o.created_at,o.id
                LIMIT 1
                """,
                (now, now),
            ).fetchone()
            if row is None:
                db.commit()
                return None
            event_age = now - int(row["timestamp_ms"]) // 1000
            created_age = now - int(row["created_at"])
            if (
                created_age > OUTBOX_MAX_AGE_SECONDS
                or event_age > OUTBOX_MAX_AGE_SECONDS
                or event_age < -5
            ):
                db.execute(
                    "UPDATE outbox SET status='expired',lease_until=0,"
                    "last_error_class='EventOutsideRelayWindow' WHERE id=?",
                    (row["outbox_id"],),
                )
                db.commit()
                return {"expired": True}
            db.execute(
                """
                UPDATE outbox SET status='inflight',lease_until=?,attempts=attempts+1
                WHERE id=?
                """,
                (now + OUTBOX_LEASE_SECONDS, row["outbox_id"]),
            )
            db.commit()
            item = dict(row)
            item["attempts"] += 1
            return item

    def complete_outbox(self, outbox_id: int, *, http_status: int = 204) -> None:
        with self._connect() as db:
            db.execute(
                """
                UPDATE outbox SET status='delivered',delivered_at=?,lease_until=0,
                    last_http_status=?,last_error_class=NULL
                WHERE id=?
                """,
                (int(time.time()), http_status, outbox_id),
            )

    def fail_outbox(
        self, outbox_id: int, attempts: int, error_class: str, *, now: int | None = None
    ) -> None:
        now = now if now is not None else int(time.time())
        if attempts >= OUTBOX_MAX_ATTEMPTS:
            status = "dead"
            next_attempt = now
        else:
            status = "pending"
            next_attempt = now + min(2 ** min(attempts, 6), 60)
        with self._connect() as db:
            db.execute(
                """
                UPDATE outbox SET status=?,next_attempt_at=?,lease_until=0,
                    last_error_class=? WHERE id=?
                """,
                (status, next_attempt, error_class[:80], outbox_id),
            )

    def outbox_counts(self) -> dict[str, int]:
        with self._connect() as db:
            rows = db.execute("SELECT status,COUNT(*) AS n FROM outbox GROUP BY status")
            return {row["status"]: int(row["n"]) for row in rows}

    def count(self) -> int:
        with self._connect() as db:
            return int(db.execute("SELECT COUNT(*) FROM events").fetchone()[0])


class RelaySender:
    """Send only a fixed, identity-free envelope to the existing loopback relay."""

    def __init__(self, url: str, key: str):
        parsed = urlsplit(url)
        if (
            parsed.scheme != "http"
            or parsed.hostname != "127.0.0.1"
            or parsed.port != 18765
            or parsed.path != "/events"
        ):
            raise RuntimeError("Relay URL is outside the allowed loopback endpoint")
        if not re.fullmatch(r"[a-f0-9]{64}", key):
            raise RuntimeError("Relay key is invalid")
        self.key = key

    def send(self, event: dict[str, Any]) -> int:
        body = json.dumps(
            {
                "source": "keystone",
                "cameraId": event["camera_id"],
                "eventId": event["event_id"],
                "timestamp": event["timestamp_ms"],
                "description": "Keystone: identitätsfreies Diagnoseereignis.",
                "identities": [],
                "people": [],
            },
            separators=(",", ":"),
        ).encode()
        conn = http.client.HTTPConnection("127.0.0.1", 18765, timeout=3.0)
        try:
            conn.request(
                "POST",
                "/events",
                body,
                {
                    "Content-Type": "application/json",
                    "Content-Length": str(len(body)),
                    "X-Keystone-Local-Key": self.key,
                },
            )
            response = conn.getresponse()
            response.read(1024)
            if response.status != 204:
                raise RuntimeError(f"relay_http_{response.status}")
            return response.status
        finally:
            conn.close()


class OutboxDispatcher(threading.Thread):
    daemon = True

    def __init__(self, store: EventStore, sender: RelaySender, metrics: Metrics) -> None:
        super().__init__(name="keystone-outbox")
        self.store = store
        self.sender = sender
        self.metrics = metrics
        self._stop_event = threading.Event()

    def stop(self) -> None:
        self._stop_event.set()

    def run(self) -> None:
        while not self._stop_event.is_set():
            try:
                item = self.store.claim_outbox()
                if item is None:
                    self._stop_event.wait(OUTBOX_IDLE_SECONDS)
                    continue
                if item.get("expired"):
                    self.metrics.inc("outbox_expired")
                    continue
                try:
                    status = self.sender.send(item)
                except (OSError, RuntimeError, http.client.HTTPException) as exc:
                    self.store.fail_outbox(
                        item["outbox_id"], item["attempts"], type(exc).__name__
                    )
                    self.metrics.inc("outbox_retries")
                else:
                    self.store.complete_outbox(item["outbox_id"], http_status=status)
                    self.metrics.inc("outbox_delivered")
            except sqlite3.Error:
                self.metrics.inc("outbox_errors")
                self._stop_event.wait(OUTBOX_IDLE_SECONDS)


class Metrics:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._values = {
            "received": 0,
            "accepted": 0,
            "duplicates": 0,
            "duplicate_conflicts": 0,
            "rejected": 0,
            "internal_errors": 0,
            "outbox_delivered": 0,
            "outbox_retries": 0,
            "outbox_expired": 0,
            "outbox_errors": 0,
        }
        self._last_success = 0

    def inc(self, name: str) -> None:
        with self._lock:
            self._values[name] += 1
            if name == "accepted":
                self._last_success = int(time.time())

    def render(self, store: EventStore) -> bytes:
        with self._lock:
            values = dict(self._values)
            last_success = self._last_success
        rows = [
            "# HELP s3system_keystone_ingress_events_total Event ingress outcomes.",
            "# TYPE s3system_keystone_ingress_events_total counter",
        ]
        for key, value in sorted(values.items()):
            rows.append(f's3system_keystone_ingress_events_total{{result="{key}"}} {value}')
        rows.extend([
            "# HELP s3system_keystone_ingress_last_success_timestamp_seconds "
            "Last accepted event time.",
            "# TYPE s3system_keystone_ingress_last_success_timestamp_seconds gauge",
            f"s3system_keystone_ingress_last_success_timestamp_seconds {last_success}",
            "# HELP s3system_keystone_ingress_events_stored Number of retained metadata records.",
            "# TYPE s3system_keystone_ingress_events_stored gauge",
            f"s3system_keystone_ingress_events_stored {store.count()}",
        ])
        for status, value in sorted(store.outbox_counts().items()):
            rows.append(f's3system_keystone_outbox_items{{status="{status}"}} {value}')
        return ("\n".join(rows) + "\n").encode()


class IngressHandler(BaseHTTPRequestHandler):
    server_version = "S3SYSTEM-Keystone-Extensions"
    sys_version = ""

    def setup(self) -> None:
        self.request.settimeout(4.0)
        super().setup()

    def log_message(self, _format: str, *_args: Any) -> None:
        # Never log client payload, camera IDs, names, or authorization headers.
        return

    @property
    def app(self) -> IngressServer:
        return self.server  # type: ignore[return-value]

    def _send(self, status: int, payload: dict[str, Any]) -> None:
        raw = json.dumps(payload, separators=(",", ":")).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def do_GET(self) -> None:
        path = urlsplit(self.path).path
        if path == "/healthz":
            try:
                self.app.store.count()
            except sqlite3.Error:
                self._send(503, {"ok": False})
                return
            self._send(200, {"ok": True})
        elif path == "/metrics":
            try:
                body = self.app.metrics.render(self.app.store)
            except sqlite3.Error:
                self._send(503, {"error": "temporarily_unavailable"})
                return
            self.send_response(200)
            self.send_header("Content-Type", "text/plain; version=0.0.4; charset=utf-8")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
        else:
            self._send(404, {"error": "not_found"})

    def do_POST(self) -> None:
        if urlsplit(self.path).path != "/v1/events":
            self._send(404, {"error": "not_found"})
            return

        expected = "Bearer " + self.app.token
        auth_headers = self.headers.get_all("Authorization", [])
        provided = auth_headers[0] if len(auth_headers) == 1 else ""
        if not hmac.compare_digest(provided, expected):
            self.app.metrics.inc("rejected")
            self._send(401, {"error": "unauthorized"})
            return

        if len(self.headers.get_all("Content-Type", [])) != 1:
            self.app.metrics.inc("rejected")
            self._send(400, {"error": "exactly_one_content_type_required"})
            return
        content_type = self.headers.get("Content-Type", "").split(";", 1)[0].strip().lower()
        if content_type != "application/json":
            self.app.metrics.inc("rejected")
            self._send(415, {"error": "unsupported_media_type"})
            return

        if self.headers.get("Transfer-Encoding"):
            self.app.metrics.inc("rejected")
            self._send(400, {"error": "transfer_encoding_not_supported"})
            return

        if len(self.headers.get_all("Content-Length", [])) != 1:
            self.app.metrics.inc("rejected")
            self._send(400, {"error": "exactly_one_content_length_required"})
            return

        raw_length = self.headers.get("Content-Length")
        if raw_length is None:
            self.app.metrics.inc("rejected")
            self._send(411, {"error": "content_length_required"})
            return
        try:
            length = int(raw_length)
        except ValueError:
            self.app.metrics.inc("rejected")
            self._send(400, {"error": "invalid_content_length"})
            return
        if length <= 0:
            self.app.metrics.inc("rejected")
            self._send(400, {"error": "empty_body"})
            return
        if length > MAX_BODY_BYTES:
            self.app.metrics.inc("rejected")
            self._send(413, {"error": "payload_too_large"})
            return

        try:
            body = self.rfile.read(length)
            if len(body) != length:
                raise PayloadError("Incomplete request body")
            self.app.metrics.inc("received")
            event = normalise_event(body)
            result = self.app.store.store(event)
            if result == "accepted":
                self.app.metrics.inc("accepted")
                self._send(202, {"status": "accepted"})
            else:
                metric = "duplicates" if result == "duplicate" else "duplicate_conflicts"
                self.app.metrics.inc(metric)
                self._send(202, {"status": result})
        except PayloadError as exc:
            self.app.metrics.inc("rejected")
            # Deliberately return only a stable error category, not input content.
            self._send(400, {"error": "invalid_event", "detail": str(exc)[:160]})
        except (sqlite3.Error, OSError):
            self.app.metrics.inc("internal_errors")
            self._send(503, {"error": "temporarily_unavailable"})

    def do_PUT(self) -> None:
        self.send_response(405)
        self.send_header("Allow", "POST, GET")
        self.send_header("Content-Length", "0")
        self.end_headers()

    def do_DELETE(self) -> None:
        self.send_response(405)
        self.send_header("Allow", "POST, GET")
        self.send_header("Content-Length", "0")
        self.end_headers()

    def do_PATCH(self) -> None:
        self.send_response(405)
        self.send_header("Allow", "POST, GET")
        self.send_header("Content-Length", "0")
        self.end_headers()


class IngressServer(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True
    request_queue_size = 32

    def __init__(self, settings: Settings, store: EventStore, metrics: Metrics):
        self.token = settings.token
        self.store = store
        self.metrics = metrics
        super().__init__((settings.host, settings.port), IngressHandler)


def serve(settings: Settings) -> None:
    store = EventStore(settings.database)
    metrics = Metrics()
    server = IngressServer(settings, store, metrics)
    dispatcher = None
    if settings.relay_url and settings.relay_key:
        dispatcher = OutboxDispatcher(
            store, RelaySender(settings.relay_url, settings.relay_key), metrics
        )
        dispatcher.start()
    try:
        server.serve_forever(poll_interval=0.5)
    finally:
        if dispatcher is not None:
            dispatcher.stop()
            dispatcher.join(timeout=5.0)
        server.server_close()


def main() -> None:
    settings = Settings.from_env()
    serve(settings)


if __name__ == "__main__":
    main()
