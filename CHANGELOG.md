# Changelog

## Unreleased

### Added
- Authenticated loopback-only HTTP ingress for the documented Keystone event webhook.
- 64 KiB request body limit, strict JSON/content-type/header checks and timestamp/identifier validation.
- Privacy-minimised event envelope that drops camera names, free-form descriptions, attributes, identities, people, thumbnails and unknown fields.
- SQLite event metadata store with WAL, FULL synchronous commits, schema versioning, idempotency, 30-day retention and a 100,000-row cap.
- Loopback health and Prometheus metrics endpoints.
- Hardened systemd deployment template and deployment/contract documentation.
- Synthetic contract tests for HTTP, persistence, privacy, authentication, bounds and duplicate deliveries.

### Not yet enabled
- Production Keystone webhook integration.
- Downstream fan-out/outbox to the existing diagnostic relay and HERMES.
- Event-frame retrieval and AI workers.
