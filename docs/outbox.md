# Durable event outbox

## Transaction boundary

An accepted Keystone event is normalized and inserted into the `events` table. Its outbox work item is inserted in the same `BEGIN IMMEDIATE` transaction. The ingress returns HTTP 202 only after SQLite commits both rows. A duplicate event does not create another outbox item.

## State model

- `pending`: eligible after `next_attempt_at`.
- `inflight`: leased for 10 seconds by the dispatcher.
- `delivered`: local relay returned HTTP 204.
- `expired`: event timestamp/queue age is outside the relay's 90-second freshness budget.
- `dead`: eight attempts failed; requires review/replay tooling (not implemented yet).

The dispatcher retries transient HTTP/socket errors with exponential backoff capped at 60 seconds. It never writes response bodies or exception messages to the database; only a bounded exception class is retained. The outbox does not store raw webhook JSON or thumbnail bytes.

## Optional relay target

When both variables are configured, a background worker sends a fixed envelope to `http://127.0.0.1:18765/events` using the existing relay's `X-Keystone-Local-Key` contract:

- `source=keystone`
- opaque `cameraId` and `eventId`
- notification `timestamp`
- fixed identity-free description
- `identities=[]` and `people=[]`

The target is hard-restricted to loopback port 18765 and path `/events`. The local relay still applies its own camera allowlist and upstream sanitization. The extension must not reuse the ingress Bearer token or upstream webhook key as the local relay key.

A relay HTTP 204 means the relay accepted or intentionally filtered the event; it does not prove that the Home Assistant receiver or a mobile notification displayed it. The current relay filters to its own configured camera allowlist. This extension must not widen or copy that allowlist without a separate privacy review.

## Current status

The outbox and sender are implemented and tested with synthetic events and a fake HTTP connection. The real local relay key is not configured in this repository, and the production Keystone webhook has not been changed. A complete live fan-out test is still required before activation.

## Secret handling

The ingress Bearer token is provided by systemd `LoadCredential=ingress-token:/etc/s3system/credentials/ingress-token`. The app reads it from `CREDENTIALS_DIRECTORY`; it refuses the legacy secret environment variable when credential mode is active. The optional relay key uses a second `LoadCredential=relay-key:...` entry in a systemd drop-in. Non-secret ports, paths and relay URL remain in the environment file.
