# Module 07 — Testing and End-to-End Traces

**Why this module matters:** Reading tests and CI reveals the project's real contract — and walking complete end-to-end traces cements every layer together into one working mental model.

**Prerequisites:** [Module 06 — Async Jobs and Operations](../06-async-jobs-and-operations/README.md).

**Paths & symbols covered:**
- `pytest.ini`, `.github/workflows/ci.yml`
- `tests/`: `conftest.py`, `factories.py`, `test_common.py`, `test_authentication.py`, `test_subscriptions.py`, `test_api_keys.py`, `test_dashboard.py`

## Lessons

1. [07.1 Pytest fixtures, factories, test settings, and CI pipeline](07.1-pytest-fixtures-and-ci-pipeline.md) — How tests isolate data, seed plans automatically, and run in 5 CI jobs.
2. [07.2 End-to-end traces and debugging exercises](07.2-end-to-end-traces-and-debugging.md) — Capstone trace drills across registration, API-key requests, billing, analytics, and known gaps.

## Completion checkpoint

You can explain how every test gets canonical plans automatically, list all 5 GitHub Actions CI jobs, and diagnose realistic bugs using the codebase's exact files and symbols without guessing.

**After this module:** Review [open-questions.md](../open-questions.md) and mark your course complete in [progress.md](../progress.md).
