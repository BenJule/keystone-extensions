# Keystone event-frame client

## Verified upstream contract

The installed Keystone v0.1.14 implementation exposes:

- `GET /api/events/{event_id}/frames`
- JSON response with `eventId` and `frames[]`
- each frame has `timestampMs`, `offsetMs`, `contentType=image/jpeg`, and `dataUrl=data:image/jpeg;base64,...`
- HTTP 404 when the frame cache no longer contains that event
- HTTP 403 when the request source is not in the web UI's `allowed_clients` list (when that list is configured)

The upstream frame cache is process-local: up to 120 events, 8 frames per event, 24 MiB total, 24-hour TTL, and 250 KiB per JPEG. Keystone reads do not extend the frame expiry.

## Client safeguards

`src/keystone_extensions/frames.py` is separate from the ingress and has no persistence code.

- Only `http://127.0.0.1:<port>` is accepted. No remote hosts, HTTPS downgrade, credentials, query strings or redirects.
- Request timeout is bounded to 0.1–10 seconds.
- Event IDs are restricted to a safe 128-character path segment.
- Response is capped at 3 MiB; at most 8 frames, 250 KiB each, 2 MiB total.
- Each frame must be a JPEG data URL with valid base64 and strictly increasing millisecond timestamps.
- No cookies, credentials, or Keystone internal Python imports are used.
- JPEG bytes are returned as immutable in-memory `EventFrame` objects. They are never stored in SQLite, files, logs or Prometheus labels.

## Current installation's access policy

The current Keystone web UI binds on port 8088 and is configured with a non-empty `allowed_clients` list. The extension's loopback request is not currently on that allowlist, so a call from the extension receives HTTP 403 until an administrator deliberately adds the loopback client to Keystone's `web.allowed_clients` setting and restarts Keystone.

This repository does not change that policy or the live Keystone config automatically. Do not clear the allowlist or expose the web UI broadly to make frame retrieval work. A minimal `127.0.0.1` / `127.0.0.1/32` entry should be reviewed as a separate access-control change. The client treats 403 as a hard failure.

## Testing

Synthetic local HTTP fixtures cover successful retrieval, path encoding, 404/403 behavior, redirects and other status codes, event mismatch, malformed base64, wrong MIME type, duplicate/unordered frames, 9-frame responses, per-frame size and total response size. All image bytes used in tests are synthetic and never persist to disk.
