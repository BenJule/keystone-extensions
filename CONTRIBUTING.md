# Contributing

This project is pre-alpha. Discuss a substantial feature before opening a large pull request.

## Rules

- Do not submit private camera data, real event payloads, clips, thumbnails, credentials or personally identifying information.
- Use synthetic fixtures in tests.
- Keep Keystone integration behind documented interfaces. Do not patch Keystone's installed files or import private internals.
- Add tests for malformed input, size limits, timeouts, retries, duplicate delivery and unknown versions.
- Document data collection, storage, retention, deletion and model licensing for every AI feature.
- Keep risky behavior disabled by default. Identity publication requires explicit opt-in and an audit trail.
- Run pytest and ruff check . before submitting.

## Development

~~~bash
python -m venv .venv
. .venv/bin/activate
python -m pip install -e '.[dev]'
pytest
ruff check .
~~~
