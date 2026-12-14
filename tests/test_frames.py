from __future__ import annotations

import base64
import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from keystone_extensions.frames import (
    MAX_FRAME_BYTES,
    EventFrame,
    FrameAPIError,
    FrameClient,
    FrameUnavailable,
)


class FrameFixture:
    def __init__(self, status=200, document=None, headers=None):
        self.status = status
        self.document = document or {}
        self.headers = headers or {}

    def __enter__(self):
        fixture = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, _format, *_args):
                return

            def do_GET(self):
                fixture.path = self.path
                body = json.dumps(fixture.document, separators=(",", ":")).encode()
                self.send_response(fixture.status)
                self.send_header("Content-Type", "application/json")
                for name, value in fixture.headers.items():
                    self.send_header(name, value)
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                if fixture.status == 200:
                    self.wfile.write(body)

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.client = FrameClient(
            f"http://127.0.0.1:{self.server.server_port}",
            timeout_seconds=1.5,
        )
        return self

    def __exit__(self, *_args):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=2)


def data_url(data: bytes) -> str:
    return "data:image/jpeg;base64," + base64.b64encode(data).decode("ascii")


def frame(event_id="evt-1", timestamp=1_765_200_000_000, data=b"\xff\xd8synthetic-jpeg\xff\xd9"):
    return {
        "timestampMs": timestamp,
        "offsetMs": 0,
        "contentType": "image/jpeg",
        "dataUrl": data_url(data),
    }


def document(event_id="evt-1", frames=None):
    return {"eventId": event_id, "frames": frames if frames is not None else [frame()]}


def test_frame_client_accepts_valid_jpeg_frame_in_memory():
    with FrameFixture(document=document()) as fixture:
        frames = fixture.client.fetch("evt-1")
    assert len(frames) == 1
    assert isinstance(frames[0], EventFrame)
    assert frames[0].timestamp_ms == 1_765_200_000_000
    assert frames[0].jpeg == b"\xff\xd8synthetic-jpeg\xff\xd9"
    assert fixture.path == "/api/events/evt-1/frames"


def test_frame_client_encodes_event_id_as_one_path_segment():
    with FrameFixture(document=document(event_id="evt:1")) as fixture:
        frames = fixture.client.fetch("evt:1")
    assert len(frames) == 1
    assert fixture.path == "/api/events/evt%3A1/frames"


def test_frame_client_refuses_non_loopback_or_unsafe_base_urls():
    for url in (
        "https://127.0.0.1:8088",
        "http://example.test:8088",
        "http://127.0.0.1",
        "http://127.0.0.1:8088/private",
        "http://user:pass@127.0.0.1:8088",
        "http://127.0.0.1:8088/?x=1",
    ):
        with pytest.raises(ValueError):
            FrameClient(url)


def test_frame_client_rejects_bad_event_ids_before_network():
    with FrameFixture(document=document()) as fixture:
        for event_id in ("", "../secret", "a/b", "x" * 129, "has spaces"):
            with pytest.raises(ValueError):
                fixture.client.fetch(event_id)


def test_frame_client_maps_404_to_frame_unavailable():
    with FrameFixture(status=404) as fixture:
        with pytest.raises(FrameUnavailable):
            fixture.client.fetch("evt-1")


def test_frame_client_maps_403_to_policy_error():
    with FrameFixture(status=403) as fixture:
        with pytest.raises(FrameAPIError, match="allowed_clients"):
            fixture.client.fetch("evt-1")


@pytest.mark.parametrize("status", [301, 302, 401, 429, 500, 503])
def test_frame_client_rejects_non_200_statuses(status):
    with FrameFixture(status=status) as fixture:
        with pytest.raises(FrameAPIError, match=f"HTTP {status}"):
            fixture.client.fetch("evt-1")


def test_frame_client_rejects_event_id_mismatch():
    with FrameFixture(document=document(event_id="another")) as fixture:
        with pytest.raises(FrameAPIError, match="does not match"):
            fixture.client.fetch("evt-1")


@pytest.mark.parametrize(
    "frames",
    [
        [],
        [frame(timestamp=1_765_200_000_001), frame(timestamp=1_765_200_000_000)],
        [frame(timestamp=True)],
        [frame(data=b"")],
        [{**frame(), "contentType": "image/png"}],
        [{**frame(), "dataUrl": "data:image/png;base64,AAAA"}],
        [{**frame(), "dataUrl": "data:image/jpeg;base64,%%%"}],
    ],
)
def test_frame_client_rejects_invalid_frame_records(frames):
    with FrameFixture(document=document(frames=frames)) as fixture:
        with pytest.raises(FrameAPIError):
            fixture.client.fetch("evt-1")


def test_frame_client_rejects_more_than_eight_frames():
    frames = [
        frame(timestamp=1_765_200_000_000 + i, data=b"jpeg" + bytes([i]))
        for i in range(9)
    ]
    with FrameFixture(document=document(frames=frames)) as fixture:
        with pytest.raises(FrameAPIError, match="frame count"):
            fixture.client.fetch("evt-1")


def test_frame_client_rejects_frame_over_250kib():
    large = b"x" * (MAX_FRAME_BYTES + 1)
    with FrameFixture(document=document(frames=[frame(data=large)])) as fixture:
        with pytest.raises(FrameAPIError, match="bytes exceed"):
            fixture.client.fetch("evt-1")


def test_frame_client_rejects_response_over_three_mib():
    huge = {"eventId": "evt-1", "frames": [], "extra": "x" * (3 * 1024 * 1024)}
    with FrameFixture(document=huge) as fixture:
        with pytest.raises(FrameAPIError, match="response exceeds"):
            fixture.client.fetch("evt-1")


def test_frame_client_rejects_non_jpeg_content_type():
    with FrameFixture(document=document()) as fixture:
        fixture.headers["Content-Type"] = "text/plain"
        with pytest.raises(FrameAPIError, match="did not return JSON"):
            fixture.client.fetch("evt-1")


def test_frame_client_returns_sorted_timestamps_and_keeps_offsets():
    frames = [
        {**frame(timestamp=1_765_200_000_000), "offsetMs": 0},
        {**frame(timestamp=1_765_200_000_050), "offsetMs": 50},
    ]
    with FrameFixture(document=document(frames=frames)) as fixture:
        result = fixture.client.fetch("evt-1")
    assert [x.offset_ms for x in result] == [0, 50]
