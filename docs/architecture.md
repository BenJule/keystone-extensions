# Architecture

## Boundary

S3SYSTEM Keystone Extensions is a separate application/service. It does not import Keystone's private Python modules, monkey-patch the runtime, replace the Keystone executable, or share its writable state directory.

~~~text
UniFi Protect
    |
    v
Keystone (official upstream)
    | HTTP webhook / MQTT / documented event API
    v
S3SYSTEM Keystone Extensions
    |-- normalized event envelope
    |-- bounded event/frame retrieval
    |-- local feature workers (future)
    |-- review and correction store (future)
    |
    +--> DOMUS HERMES / Home Assistant (explicit adapters)
~~~

## Initial adapter contract

The current implementation lives in `src/keystone_extensions/ingress.py`. It is loopback-only, authenticated, and persists only a minimal event index. It deliberately omits free-form content and all identity/media fields. It is not connected to the production webhook until the existing diagnostic relay can be preserved through a tested fan-out/outbox.

The first adapter will accept only documented Keystone event notifications. Before implementation is enabled, verify against the exact supported Keystone version:

- authentication/signature or another defensible request-authentication mechanism;
- payload size and content-type limits;
- event identifier and idempotency behavior;
- exact timestamp semantics and timezone;
- camera identifier/name fields;
- thumbnail encoding and size limits;
- retry and delivery behavior.

The v0.1.14 release notes document cameraName, eventTimestampMs, optional bounded inline JPEG thumbnails, and the event frames endpoint. This is not a complete payload schema. The adapter must not invent missing fields or trust camera names as unique identifiers.

## Event processing

1. Authenticate and size-limit the ingress request.
2. Parse into a versioned internal envelope.
3. Validate timestamps, types and bounds.
4. Deduplicate using a documented stable event identifier where available; otherwise do not claim exactly-once processing.
5. Persist only the minimum metadata required by enabled features.
6. Retrieve frames only when required, with request and byte budgets.
7. Fetch short-lived event frames through the local loopback API when an enabled feature needs them. Validate frame type, timestamp, count and byte limits before handing bytes to an in-memory worker.
8. Run local workers asynchronously with bounded queues and explicit timeouts.
9. Emit normalized results through a durable outbox to independent opt-in adapters.

The current outbox persists only a fixed identity-free event envelope. The optional relay dispatcher can forward to the existing loopback diagnostic relay using its dedicated local key. It uses a lease, exponential retry, dead-letter state and a short freshness window. The outbox commit is in the same SQLite transaction as the event row.

Failures must be observable and must not block Keystone's own event processing.

## Pet recognition lifecycle (planned)

- Registration: user creates an animal profile and intentionally supplies reference images.
- Enrollment: local model computes reference embeddings; original images remain local and access-controlled.
- Shadow mode: event crops are compared locally, but no name is published to Protect or another system.
- Review: a human accepts, rejects or corrects a candidate. Corrections are recorded with provenance.
- Publication: disabled by default; requires a separate explicit setting and an end-to-end compatibility test for the target Keystone/Protect versions.

Similarity and margin thresholds are calibration parameters, not probabilities. Unknown/ambiguous matches must remain unknown. A correction must never silently become a new reference image; reference enrollment is a separate explicit action.

## Data stores

Future stores must be isolated under an extension-owned data directory, with:
- explicit schema versions and migrations;
- retention and deletion controls;
- encrypted backups where appropriate;
- no shared database migrations against Keystone's internal PostgreSQL schema;
- export and deletion per registered animal.

## Observability

Every worker should expose health, queue depth, latency, failures, last-success time and model/backend identity. Metrics must avoid camera names, identities and raw event text as labels.
