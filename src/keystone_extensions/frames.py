"""Bounded, ephemeral client for Keystone's documented event-frame API.

Frame bytes are returned to the caller only. This module never writes image
content to disk or SQLite.
"""
from __future__ import annotations

import base64
import binascii
import http.client
import json
import re
from dataclasses import dataclass
from urllib.parse import quote, urlsplit

MAX_RESPONSE_BYTES = 3 * 1024 * 1024
MAX_FRAMES_PER_EVENT = 8
MAX_FRAME_BYTES = 250 * 1024
MAX_TOTAL_FRAME_BYTES = 2 * 1024 * 1024
_DEFAULT_TIMEOUT_SECONDS = 3.0
_EVENT_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.:-]{0,127}$")
_DATA_URL_PREFIX = "data:image/jpeg;base64,"


class FrameAPIError(RuntimeError):
    """The Keystone frame API could not return a valid response."""


class FrameUnavailable(FrameAPIError):
    """The event is no longer present in Keystone's process-local frame cache."""


@dataclass(frozen=True, slots=True)
class EventFrame:
    timestamp_ms: int
    offset_ms: int
    jpeg: bytes


class FrameClient:
    """Fetch event keyframes from a loopback Keystone web API."""

    def __init__(
        self,
        base_url: str = "http://127.0.0.1:8088",
        *,
        timeout_seconds: float = _DEFAULT_TIMEOUT_SECONDS,
    ) -> None:
        parsed = urlsplit(base_url)
        if (
            parsed.scheme != "http"
            or parsed.hostname != "127.0.0.1"
            or parsed.port is None
            or not 1024 <= parsed.port <= 65535
            or parsed.path not in ("", "/")
            or parsed.query
            or parsed.fragment
            or parsed.username is not None
            or parsed.password is not None
        ):
            raise ValueError("Frame API must be an HTTP loopback URL with an explicit port")
        if not 0.1 <= timeout_seconds <= 10:
            raise ValueError("Frame API timeout must be between 0.1 and 10 seconds")
        self.port = parsed.port
        self.timeout_seconds = timeout_seconds

    def fetch(self, event_id: str) -> tuple[EventFrame, ...]:
        """Fetch and validate one event's JPEG frames, returning in-memory bytes only."""
        if not isinstance(event_id, str) or not _EVENT_ID_RE.fullmatch(event_id):
            raise ValueError("event_id contains unsupported characters or exceeds 128 characters")

        path = f"/api/events/{quote(event_id, safe='')}/frames"
        connection = http.client.HTTPConnection(
            "127.0.0.1", self.port, timeout=self.timeout_seconds
        )
        try:
            connection.request(
                "GET",
                path,
                headers={
                    "Accept": "application/json",
                    "Accept-Encoding": "identity",
                    "Cache-Control": "no-store",
                    "Connection": "close",
                },
            )
            response = connection.getresponse()
            if response.status == 404:
                raise FrameUnavailable("Keystone no longer has frames for this event")
            if response.status == 403:
                raise FrameAPIError(
                    "Keystone web API denied this client; check its allowed_clients policy"
                )
            if response.status != 200:
                raise FrameAPIError(f"Keystone frame API returned HTTP {response.status}")

            content_type = response.getheader("Content-Type", "").split(";", 1)[0].lower()
            if content_type != "application/json":
                raise FrameAPIError("Keystone frame API did not return JSON")
            content_length = response.getheader("Content-Length")
            if content_length is not None:
                try:
                    declared_length = int(content_length)
                except ValueError as exc:
                    message = "Keystone frame API returned invalid Content-Length"
                    raise FrameAPIError(message) from exc
                if declared_length <= 0 or declared_length > MAX_RESPONSE_BYTES:
                    raise FrameAPIError("Keystone frame response exceeds the size limit")

            body = response.read(MAX_RESPONSE_BYTES + 1)
            if not body or len(body) > MAX_RESPONSE_BYTES:
                raise FrameAPIError("Keystone frame response is empty or too large")
        except (OSError, http.client.HTTPException) as exc:
            message = f"Keystone frame API transport failed ({type(exc).__name__})"
            raise FrameAPIError(message) from exc
        finally:
            connection.close()

        try:
            document = json.loads(body.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError, RecursionError) as exc:
            raise FrameAPIError("Keystone frame API returned invalid JSON") from exc

        if not isinstance(document, dict) or document.get("eventId") != event_id:
            raise FrameAPIError("Keystone frame response eventId does not match the request")
        raw_frames = document.get("frames")
        if not isinstance(raw_frames, list) or not 1 <= len(raw_frames) <= MAX_FRAMES_PER_EVENT:
            raise FrameAPIError("Keystone frame response has an invalid frame count")

        result: list[EventFrame] = []
        total_bytes = 0
        previous_timestamp = -1
        for item in raw_frames:
            if not isinstance(item, dict):
                raise FrameAPIError("Keystone frame entry must be an object")
            timestamp = item.get("timestampMs")
            offset = item.get("offsetMs")
            if (
                isinstance(timestamp, bool)
                or not isinstance(timestamp, int)
                or timestamp < 946684800000
                or isinstance(offset, bool)
                or not isinstance(offset, int)
                or offset < 0
                or timestamp <= previous_timestamp
            ):
                raise FrameAPIError("Keystone frame timestamps are invalid or unordered")
            if item.get("contentType") != "image/jpeg":
                raise FrameAPIError("Keystone frame content type is not JPEG")
            data_url = item.get("dataUrl")
            if not isinstance(data_url, str) or not data_url.startswith(_DATA_URL_PREFIX):
                raise FrameAPIError("Keystone frame data URL is invalid")
            encoded = data_url[len(_DATA_URL_PREFIX):]
            if not encoded or len(encoded) > ((MAX_FRAME_BYTES + 2) // 3) * 4:
                raise FrameAPIError("Keystone frame data URL exceeds the size limit")
            try:
                jpeg = base64.b64decode(encoded, validate=True)
            except (binascii.Error, ValueError) as exc:
                raise FrameAPIError("Keystone frame contains invalid base64") from exc
            if not jpeg or len(jpeg) > MAX_FRAME_BYTES:
                raise FrameAPIError("Keystone frame bytes exceed the size limit")
            total_bytes += len(jpeg)
            if total_bytes > MAX_TOTAL_FRAME_BYTES:
                raise FrameAPIError("Combined Keystone frame bytes exceed the size limit")
            result.append(EventFrame(timestamp_ms=timestamp, offset_ms=offset, jpeg=jpeg))
            previous_timestamp = timestamp

        return tuple(result)
