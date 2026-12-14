# Compatibility and updates

## Release policy

The extension release version is independent of Keystone. Every extension release declares:
- minimum and maximum tested Keystone version;
- supported Protect version range, where relevant;
- Python/runtime requirements;
- configuration schema version;
- database schema version;
- model names, hashes, licenses and acquisition instructions.

No untested Keystone version is silently assumed compatible.

## Upgrade pipeline

1. Detect a new upstream Keystone release.
2. Read its release notes and compare API/payload changes.
3. Build a disposable test environment from a pinned image/tag.
4. Run unit, contract, integration and privacy regression tests.
5. Back up extension configuration and data.
6. Test schema migration and rollback.
7. Publish a compatibility matrix and release notes.
8. Promote to production only after a manual approval step.

## Rollback

- Keep Keystone and extension deployments independently versioned.
- Keep the previous extension artifact and configuration.
- Use forward-only data migrations only when a tested restore path exists.
- Do not reset AI Key adoption, alter device MAC identity, or change Protect pairing as part of an ordinary extension update.
- Any upstream upgrade requiring re-adoption is a separate manually approved maintenance operation.

## Supported interface preference

1. Documented HTTP webhook and event/frame API.
2. Documented MQTT notifications.
3. Explicit upstream extension point or reviewed upstream PR.
4. Private/internal APIs only as a last resort, behind a disabled-by-default adapter with an explicit compatibility warning.

## Current baseline

The project owner has an existing Keystone v0.1.14 installation. That is a local environment baseline, not yet a certified support range. No runtime compatibility claim is made by this initial scaffold.

## Exact release gate

The compatibility module checks the exact full Git commit and version of both release candidates. Unknown pairs, missing regression or rollback evidence, unverified service integration, missing backup verification and missing approval block promotion. This is a decision helper only: evidence must come from a trusted local pipeline. It does not authenticate evidence, discover releases, install updates or perform rollback.

GitHub's annotated-tag signature result is reported separately from tag-to-commit
resolution. Resolving a tag to a SHA does not mean the tag or commit was signed.
The local tracked-worktree cleanliness check is also separate from commit equality;
it does not claim that ignored files or external runtime state match the Git tree.
GitHub release immutability and per-asset SHA-256 digests are exposed as metadata
when available. Missing digests or unsigned tags remain visible policy inputs and
never silently become trusted. This discovery component never authorizes install.

### Live reference check (14 December 2026)

The read-only checker resolved the official Keystone v0.1.14 annotated tag
to commit 1e7dfdd155f4f959447b659fe739777e9c88e2e7; CT138 reports the same
HEAD and a clean tracked working tree. GitHub's tag-object verification
reported verified=false, reason unsigned; the release metadata also
reported immutable=false. Therefore this is an exact commit match, not a
signed-source or immutable-release trust assertion. No update is authorized.
The extensions repository currently returns HTTP 404 for its latest stable
release endpoint and is reported as NO_STABLE_RELEASE.

GitHub's commit-object verification is checked separately from annotated-tag
verification. A signed commit does not imply a signed release tag, and a signed
tag does not imply an immutable GitHub Release. Each signal is reported
independently. This project intentionally does not store raw signatures or
signed payloads in its status output.

For the checked Keystone v0.1.14 release, GitHub reports the annotated tag
signature as unsigned, while the target commit signature is verified with
reason valid. The two outcomes are intentionally not collapsed into one
release trust flag. The published release is currently not marked immutable
and has no uploaded release assets with per-asset digests.

## Backup evidence gate

Backup evidence must identify the intended guest and archive, use timezone-aware timestamps, and be no older than the configured maximum (default 24 hours). Integrity, required-path coverage and an isolated restore test must all pass. Archive presence alone is insufficient. Restore tests must never start a duplicate adopted device on the production network. The policy helper does not create, restore or authenticate backups; a trusted local verifier must supply the evidence.
