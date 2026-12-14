# S3SYSTEM Keystone Extensions

**Update-safe extensions and integrations for Keystone**, the open-source virtual AI Key and AI Port for UniFi Protect.

> **Status: pre-alpha, Phase 1 implemented locally.** The repository now includes an authenticated, loopback-only Keystone event ingress with a privacy-minimising SQLite event index, idempotency, bounded retention, Prometheus metrics and contract tests. It has not been connected to the production Keystone webhook. No Keystone internals are patched or copied here.

## Goals

- Add optional capabilities around Keystone without modifying its installed package or forking its runtime by default.
- Keep the official Keystone release independently upgradeable.
- Prefer documented, versioned interfaces: HTTP webhooks, MQTT and documented event/frame APIs.
- Keep processing local by default. No camera media, identities or event payloads are sent to hosted services unless a future feature is explicitly configured.
- Make every feature opt-in, observable, testable and reversible.
- Treat recognition scores as similarity signals, not probabilities or proof of identity.

## Planned capabilities

1. **Pet recognition (local, opt-in):** per-animal reference galleries, human review/correction, shadow mode and optional publication into downstream summaries only after explicit enablement and compatibility validation.
2. **Camera intelligence profiles:** per-camera routing and policy outside Keystone's core, where supported by stable interfaces.
3. **Cross-camera event context:** correlate event metadata with bounded time windows and explicit camera relationships; never infer a person's identity from correlation alone.
4. **Event quality and false-positive review:** auditable feedback loops for animal, vehicle and license-plate detections.
5. **DOMUS / Home Assistant integration:** deliver normalized, privacy-filtered events to HERMES and Home Assistant.

The roadmap is incremental. A capability is not implemented merely because it appears here.

## Current implementation: event ingress

The initial adapter is implemented in `src/keystone_extensions/ingress.py`.

- Accepts the documented Keystone JSON webhook at `POST /v1/events`.
- Requires a dedicated Bearer token supplied through systemd `LoadCredential` and binds only to `127.0.0.1`.
- Enforces a 64 KiB request limit, JSON content type, exactly one Content-Length and strict timestamp/identifier validation.
- Stores only minimal event metadata in an extension-owned SQLite database (WAL, FULL synchronous commits, unique event key, 30-day retention and 100,000-row cap).
- Drops camera names, free-form descriptions, attributes, identities, people, thumbnails and unknown fields. The raw body is never written to disk or logs.
- Returns HTTP 202 after the durable commit; repeated event IDs do not create duplicate rows.
- Exposes bounded-cardinality Prometheus counters at `/metrics` and liveness at `/healthz`.
- Includes an optional loopback-only client for Keystone's event-frame API; frames are strictly bounded and remain in memory.

The adapter, durable outbox and bounded event-frame client are covered by 75 local tests on Python 3.12 and 3.13. See [the webhook contract](docs/keystone-webhook-contract.md), [outbox design](docs/outbox.md), [event frames](docs/event-frames.md), and [deployment template](docs/deployment.md).

A configured outbox dispatcher sends only a fixed, identity-free envelope to the existing relay at `127.0.0.1:18765`. The relay URL and its separate local key must be explicitly configured together. Delivery uses leases, bounded retries and a 90-second age window matching the relay's own freshness policy. The ingress still returns only after the event and outbox row have committed atomically.

**Production integration is intentionally not enabled yet.** The current Keystone webhook points to an existing privacy-filtered diagnostic relay. Keystone supports one `webhook_url`; replacing it directly would interrupt the current HERMES event path. The outbox path is tested, but the live Keystone webhook has not yet been switched or fanned out.

## Update-safe integration policy

- Keystone remains an independently installed upstream dependency.
- Do not edit files under Keystone's site-packages, installed package directory, or active upstream checkout to add extension features.
- Do not depend on private Keystone Python modules or undocumented internal APIs.
- Pin and test supported Keystone versions. Unknown versions fail closed for operations that could publish data or change behavior.
- Prefer a separate service and supported event interfaces. A future adapter may consume documented webhooks/MQTT and fetch event frames through documented APIs.
- If a required feature cannot be built against a supported public interface, propose the smallest upstream change through a reviewed pull request rather than maintaining an invisible runtime patch.
- Every release must document minimum/maximum tested Keystone versions, migration steps, backup/rollback and data compatibility.

See docs/architecture.md, docs/compatibility-and-updates.md, docs/privacy-and-security.md, docs/keystone-webhook-contract.md, docs/deployment.md, and docs/roadmap.md.

## Current upstream reference

- Keystone upstream: https://github.com/seeARMS/keystone
- Keystone documentation: https://keystone.armstr.ng/docs/
- Keystone v0.1.14 release notes: https://github.com/seeARMS/keystone/releases/tag/v0.1.14

The Keystone v0.1.14 release documents HTTP webhook/MQTT event notifications, an optional bounded inline thumbnail, and GET /api/events/{event_id}/frames. The exact payload and API behavior must be verified against the supported Keystone release before an adapter is enabled.

## Development

Python 3.12+.

~~~bash
python -m venv .venv
. .venv/bin/activate
python -m pip install -e '.[dev]'
pytest
ruff check .
~~~

## License

Apache-2.0. See LICENSE.
