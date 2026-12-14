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
