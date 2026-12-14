# Keystone webhook contract (v0.1.14 baseline)

This adapter targets the documented webhook payload in the Keystone v0.1.14 documentation:

- HTTP POST with JSON body.
- `source` is `keystone`.
- `timestamp` and `eventTimestampMs` are Unix epoch milliseconds.
- `eventTimestampMs` falls back to `timestamp` if Protect does not provide an event start time.
- `cameraId` and `eventId` are opaque identifiers.
- `cameraName`, `description`, `tags`, `attributes`, `identities`, `people` are optional/variable fields.
- Webhooks may contain a JPEG data URL in `thumbnail`; Keystone omits it when it cannot keep the encoded image within 32 KiB or the JSON body within 56 KiB.
- The Keystone notifier uses a 10-second HTTP timeout and does not retry failed notifications.

The first adapter build enforces a 64 KiB maximum body, accepts JSON only, requires a bearer token in the configured `webhook_headers`, and returns after a durable SQLite commit. It never logs request contents.

## Stored envelope

Only the following fields are stored:

- `source`
- `timestamp_ms`
- `event_timestamp_ms`
- `camera_id`
- `event_id`
- `tags_json` (validated labels only)
- `body_sha256` (digest, not body)
- `body_bytes`
- `received_at`

The adapter intentionally drops `cameraName`, `description`, `attributes`, `identities`, `people`, `thumbnail`, and all unknown fields. That means no personal names, plate strings, face similarity values, raw image data or free-form event description is retained by this first phase.

The database is private to the extension, uses SQLite WAL + FULL synchronous commit, a unique key on `(source,camera_id,event_id)`, a 30-day retention limit and a 100,000-row cap. Duplicate delivery returns HTTP 202 without creating another row. A duplicate key with a different body digest is retained as the first event and counted separately; it is not overwritten.

Schema version 2 adds a transactional outbox. Each accepted event and its outbox row are committed in one SQLite transaction. The outbox stores only the event row reference, delivery state, attempts, timestamps and bounded error class. If enabled, the relay dispatcher emits a fixed identity-free message to the local diagnostic relay; it never replays the original request body or thumbnails. It retries at most eight times with exponential backoff and expires notifications outside a 90-second window, before the relay's own 120-second filter can silently discard stale events.

## Authentication and exposure

- Bearer token of at least 32 characters.
- Constant-time token comparison.
- Bind to `127.0.0.1` only; all other binds are refused.
- No TLS listener is exposed. For remote ingress, use an authenticated TLS reverse proxy and re-evaluate the trust boundary before changing the bind policy.
- Request size, media type, HTTP method and JSON structure are checked before persistence.
- Only fixed-cardinality counters are exported; camera IDs and event IDs are never Prometheus labels.
- Health and metrics endpoints are loopback-only because the entire listener binds to loopback.

## Deployment status

This is a local development implementation and contract-test target. It is not connected to the production Keystone webhook yet. Keystone currently has a single webhook URL configured for the existing diagnostic relay. Replacing that URL directly would break the existing event path. Production integration requires a deliberate local fan-out plan that preserves the current relay/HERMES path and adds this adapter as a second consumer.
