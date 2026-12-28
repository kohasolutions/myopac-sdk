# Contributing

Bug reports and small fixes are welcome. Please open an issue before a larger change.

Do not edit these by hand; they are generated from `spec/openapi.json`:
`python/src/kohasolutions/models.py`, `python/src/kohasolutions/_resources.py`, `node/src/resources.ts`.

```bash
cd python && pip install -e '.[dev]' && ruff check . && ruff format --check . && mypy && pyright && pytest
cd node && npm install && npm test
```

A change in behaviour goes into both SDKs, with a test in both. Answers that both suites need belong in
`spec/cases.json`. Never put a real patron, key or library address in a test or an issue.
