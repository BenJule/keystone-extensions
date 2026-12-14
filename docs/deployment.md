# Local deployment template

This guide is a deployment template, not an instruction to switch the live Keystone webhook. The current production webhook already feeds a local privacy-filtered diagnostic relay. Keystone supports one `webhook_url` setting, so replacing it without a fan-out adapter would interrupt the existing DOMUS/HERMES notification path.

## Install into an isolated environment

1. Create a dedicated service account and deploy the reviewed `src/keystone_extensions` package to `/opt/s3system/keystone-extensions/src`. The current runtime uses only the Python standard library, so no additional Python dependencies are required.
2. Install the systemd unit from `deploy/systemd/s3system-keystone-ingress.service`.
3. Create `/etc/s3system/keystone-extensions.env` from `deploy/example.env`. This file contains non-secret settings only.
4. Create the systemd credential directory with root ownership and mode `0700`.
5. Generate a dedicated ingress token with `openssl rand -hex 32` and store it in `/etc/s3system/credentials/ingress-token`, owned by root with mode `0600`. Do not put this token in the environment file.
6. The systemd unit loads that file with `LoadCredential`; the application reads it from systemd's private credential directory. Never reuse the relay key or HERMES credential.
7. Leave the optional relay URL unset until the existing local relay key and camera-filter behavior have been reviewed. To enable dispatch later, store the separate 64-character local relay key in a second root-only credential file, add a systemd drop-in with `LoadCredential=relay-key:/etc/s3system/credentials/relay-key`, and set `S3SYSTEM_KEYSTONE_RELAY_URL=http://127.0.0.1:18765/events` in the non-secret environment file. Do not reuse the ingress Bearer token or upstream webhook credential.
8. Start the service and verify only loopback is listening on port 18876.
9. Test with synthetic payloads before configuring any production webhook.

The service unit runs as an unprivileged dedicated account, has a private state directory, strict filesystem protections, no Linux capabilities, and bounded memory/tasks/CPU.

When relay dispatch is configured, the outbox sends only the fixed identity-free relay envelope to loopback. It retries transient failures with bounded exponential backoff, caps attempts, and expires events outside the relay's freshness window. A relay HTTP 204 means the relay accepted or intentionally filtered the event; it does not prove that a Home Assistant notification was displayed.

## Local smoke test

```bash
curl -fsS http://127.0.0.1:18876/healthz
curl -fsS http://127.0.0.1:18876/metrics
```

The events endpoint requires:

- POST `http://127.0.0.1:18876/v1/events`
- `Content-Type: application/json`
- `Authorization: Bearer <S3SYSTEM_KEYSTONE_INGRESS_TOKEN>`

## Keystone notifier configuration (future, NOT applied)

The documented Keystone notifier supports `webhook_url` and `webhook_headers`. The future target would be:

```yaml
notifier:
  webhook_url: http://127.0.0.1:18876/v1/events
  webhook_headers:
    Authorization: "Bearer <separate-ingress-token>"
```

Do not apply this yet. The durable outbox and optional local relay dispatcher are implemented and covered by synthetic tests, but the production fan-out has not been enabled. Before changing the active Keystone notifier, review the relay camera allowlist, provision the separate local relay key, test the exact existing webhook flow end-to-end, and prepare a rollback. The current active notifier must remain unchanged until that validation is complete.
