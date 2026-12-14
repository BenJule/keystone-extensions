# Privacy and security

## Defaults

- Local processing by default.
- No hosted inference or external telemetry by default.
- No raw frames, embeddings, plate text, face data, animal names or event descriptions in logs.
- No camera identifiers, private IP addresses, controller addresses or secrets in public examples.
- No model download without a pinned source, license review and checksum.
- No automatic publication of recognized identities.

## Sensitive data

Camera imagery, faces, license plates, animal reference galleries and event histories may reveal personal or household information. Treat them as sensitive data even when stored locally.

Never commit:
- live Keystone configuration or Home Assistant configuration;
- camera MACs, serials, Protect IDs or private addresses;
- API tokens, passwords, TLS private keys or webhook secrets;
- event payloads, clips, thumbnails or reference images;
- production logs or backups.

## Recognition safety

Pet recognition is intended for household animal identification, not person identification. The project does not build face recognition for people. Similarity scores are not probabilities. Ambiguous results must be marked unknown and must not trigger safety-critical actions.

## Reporting vulnerabilities

Do not publish exploitable vulnerabilities, credentials or sensitive camera data in public issues. Use GitHub's private vulnerability reporting for this repository when enabled, or contact the maintainers through a private channel.
