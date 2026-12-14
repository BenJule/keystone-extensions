# Roadmap

All items below are planned unless explicitly marked otherwise.

## Phase 0 — project foundation
- [x] Public repository and project boundary.
- [x] Update-safe architecture policy.
- [x] Privacy and compatibility rules.
- [ ] Define and test exact Keystone webhook contract.
- [ ] Add local development fixture with synthetic events only.

## Phase 1 — event adapter
- [ ] Authenticated HTTP ingress.
- [ ] Payload size/type limits and strict validation.
- [ ] Idempotent event store with schema version.
- [ ] Bounded event-frame retrieval adapter.
- [ ] Health, metrics and structured privacy-safe logs.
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
