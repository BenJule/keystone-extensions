# Roadmap

All items below are planned unless explicitly marked otherwise.

## Phase 0 — project foundation
- [x] Public repository and project boundary.
- [x] Update-safe architecture policy.
- [x] Privacy and compatibility rules.
- [x] Define the documented Keystone v0.1.14 webhook contract.
- [x] Authenticated loopback-only HTTP ingress with body/content-type limits.
- [x] Privacy-minimising normalized event envelope.
- [x] SQLite event store with idempotency, retention and row cap.
- [x] Prometheus metrics and systemd deployment template.
- [x] Synthetic webhook contract tests.
- [x] Add durable downstream outbox to preserve the existing diagnostic relay and HERMES path.
- [ ] Run end-to-end tests against a disposable Keystone instance.

## Phase 1 — event adapter
- [x] Authenticated HTTP ingress.
- [x] Payload size/type limits and strict validation.
- [x] Idempotent event store with schema version.
- [x] Health, metrics and privacy-safe logs.
- [x] Durable transactional outbox with bounded relay dispatcher, retries and dead-letter state.
- [x] Bounded, loopback-only event-frame retrieval client with in-memory JPEG validation.
- [ ] End-to-end test against a disposable Keystone instance.

## Phase 2 — pet recognition (local, shadow-only)
- [ ] Select and license-review an ONNX model.
- [ ] Model checksum and reproducible acquisition instructions.
- [ ] Per-animal reference enrollment workflow.
- [ ] Similarity + margin calibration with unknown/ambiguous state.
- [ ] Review/correction UI or CLI with provenance.
- [ ] Data export, retention and deletion.
- [ ] Shadow-mode evaluation on user-supplied local samples.
- [ ] No publishing of names to Protect in this phase.

## Phase 3 — controlled publication
- [ ] Verify supported Keystone/Protect interface for summaries.
- [ ] Explicit opt-in and per-camera allowlist.
- [ ] Human approval and audit trail.
- [ ] Fallback to unknown on stale model, low confidence or incompatibility.
- [ ] Rollback and disable switch.

## Phase 4 — camera profiles and cross-camera context
- [ ] Per-camera policy and model routing.
- [ ] Camera relationship map.
- [ ] Time-bounded event correlation.
- [ ] Distinguish event association from identity claims.
- [ ] DOMUS/HERMES and Home Assistant adapters.

## Phase 5 — release engineering
- [ ] Compatibility matrix per Keystone and Protect version.
- [ ] Automated contract tests on every upstream release candidate.
- [ ] Signed release artifacts and checksums.
- [ ] One-command update/rollback procedure.
