# 7.3 · Tests, Factories, Linting, and CI

**Time:** 35 minutes · **Before this:** [7.2 · Production topology and security](02-production-topology-and-security.md) · **Part:** [Part 7](README.md)

**You will learn:**
- How `pyproject.toml`, `pytest.ini`, `tests/conftest.py`, and `tests/factories.py` configure quality checks and test data.
- What every test in all five test files actually **proves** (`Location | Check | Proves`).
- How `.github/workflows/ci.yml` runs five parallel jobs on every push to `main` and every pull request.
- Which parts of the codebase currently have **no** automated test coverage.

## Read

> **How this repo uses pytest & factory-boy**
> - *Usually in small Django tutorials:* `TestCase` subclasses on SQLite with manual `Model.objects.create(...)` setup.
> - *In this repo:* Plain `pytest` classes running against **real PostgreSQL 16**, an `autouse=True` fixture seeding Free/Pro/Enterprise plans before every test, and `factory-boy` factories (`UserFactory`, `AdminUserFactory`, `PlanFactory`, `SubscriptionFactory`, `APIKeyFactory`).

Think of automated tests and CI like a **pre-flight checklist** that runs on every code push. Five independent jobs run in `.github/workflows/ci.yml`:

| CI job | What it runs | What failure catches |
|---|---|---|
| `lint` | `ruff check --output-format=github .` and `python manage.py check` | Unused imports, style/bug rules (`E,F,I,B,UP,W`), broken Django settings/URLs |
| `migrations` | `python manage.py makemigrations --check --dry-run` | Someone edited `models.py` and forgot to commit the migration |
| `test` | `postgres:16-alpine` service + `migrate --noinput` + `pytest -q` | Broken behavior against real PostgreSQL (including partial unique constraints!) |
| `secrets` | `gitleaks/gitleaks-action@v2` (pinned `8.24.3`, `fetch-depth: 0`) | Hardcoded secrets anywhere in Git history |
| `docker` | `cp .env.example .env && docker compose config --quiet && docker compose build web` | Invalid Compose syntax or broken `Dockerfile` |

Notice **mypy** is configured in `pyproject.toml` and installed in `requirements/development.txt`, **yet** CI does not currently run `mypy`!

### Key test coverage map (`Location | Check | Proves`)

| Location | Check | Proves |
|---|---|---|
| `tests/test_common.py` | `TestUtils` (3 tests) | `generate_secure_token` uniqueness, `hash_token` determinism, `constant_time_compare` |
| `tests/test_common.py` | `TestExceptionEnvelope.test_404_envelope` | Hit DRF route returns JSON `{"error": {"code": ...}}` (documents Django unmatched-404 caveat!) |
| `tests/test_authentication.py` | `TestRegistration` (3 tests) | Signup creates user + Free sub + token + queued email; duplicate -> `409 email_taken`; weak password -> `400` |
| `tests/test_authentication.py` | `TestEmailVerification` (3 tests) | Valid token verifies user & sets `used_at`; invalid/reused token -> `400` |
| `tests/test_authentication.py` | `TestLogin` (3 tests) | Login returns JWT pair + `user` + creates `UserSession`; unverified -> `401 email_not_verified`; wrong password -> `401` |
| `tests/test_authentication.py` | `TestLogout` (1 test) | Logout revokes matching `UserSession` (note: **without** refreshing first!) |
| `tests/test_authentication.py` | `TestPasswordReset` (3 tests) | Unknown email stays silent (0 tokens, 0 mail); known email sends mail; confirm changes password |
| `tests/test_subscriptions.py` | `TestEnrollment` (2 tests) | Enrollment works; DB partial unique constraint raises `IntegrityError` on 2nd active sub |
| `tests/test_subscriptions.py` | `TestSubscribe` (3 tests) | Upgrade replaces old active sub & sets `expires_at`; same plan -> `Conflict`; unknown -> `NotFound` |
| `tests/test_subscriptions.py` | `TestCancel` (1 test) | Cancel marks Pro `canceled` and re-enrolls in `free` |
| `tests/test_subscriptions.py` | `TestExpiry` (1 test) | Backdated active Pro sub is marked `expired` and re-enrolled in `free` |
| `tests/test_subscriptions.py` | `TestUsageQuota` (2 tests) | `record_request` increments to 2; exceeding `request_quota` raises `QuotaExceeded` |
| `tests/test_subscriptions.py` | `TestSubscriptionAPI` (3 tests) | `GET /me/`, public `GET /plans/`, `POST /subscribe/` |
| `tests/test_api_keys.py` | `TestAPIKeyCreation` (3 tests) | Plaintext returned once; Free plan rejects 2nd key (`403 api_key_limit_reached`); Pro allows multiple |
| `tests/test_api_keys.py` | `TestAPIKeyAuth` (3 tests) | `X-API-Key` succeeds on `/users/me/`; invalid & revoked keys return `401` |
| `tests/test_api_keys.py` | `TestAPIKeyRotation` (1 test) | Rotate revokes old key and returns new `sk_live_` key even on Free plan |
| `tests/test_dashboard.py` | `TestDashboardOverview`, `TestUsageSummary`, `TestDailyChart`, `TestRecentRequests` (4 tests) | Overview fields, error count, zero-filled 7-day chart, `?limit=10` |
| `tests/test_dashboard.py` | `TestSystemDashboard` (9 tests via parametrize) | Staff sees other users' logs & totals; customers get `403`; anonymous gets `401` |

*(Total: **49 test cases** across 5 files when parametrized tests expand! Counted by reading every test function — **not executed locally** because `pytest` and PostgreSQL are not installed here.)*

### Honest coverage gaps (untested today!)

- `PATCH /api/v1/users/me/`, `POST /api/v1/users/me/change-password/`, and `GET /api/v1/users/` (only `GET /users/me/` is hit via API-key auth test).
- `POST /auth/token/refresh/` (and logout-after-refresh!), `POST /auth/resend-verification/`, `GET /auth/sessions/`, `POST /auth/sessions/{id}/revoke/`.
- `POST /auth/password/reset/confirm/` invalidating other outstanding reset tokens.
- `POST /api/v1/subscriptions/cancel/` HTTP endpoint (only the service function is tested).
- `rollup_daily_usage()` and `monthly_chart()` with real `DailyUsage` rows (`test_system_monthly_chart_is_reachable_by_staff` only checks `isinstance(..., list)`!).
- `PlanScopedUserThrottle` (disabled in `test.py`!).
- `RequestIDMiddleware` header/log filter, `RequestLoggingMiddleware`, and `RequestAnalyticsMiddleware` (`response_ms` bug & `api_key` capture!).
- `HasActiveSubscription` and `HasFeature` permissions.
- `Authorization: Api-Key ...` header path (only `X-API-Key` is tested).

## Do

1. Open `pyproject.toml`, `pytest.ini`, `tests/conftest.py`, `tests/factories.py`, and `.github/workflows/ci.yml`.
2. Notice `tests/factories.py` defines `AdminUserFactory` with `role="admin"`, `is_staff=True`, `is_superuser=True`, and `APIKeyFactory` stashing `_plaintext` on the instance for tests!
3. **Do not run** `pytest` here unless you have installed `requirements/development.txt` and started PostgreSQL 16. Command to run when set up (predicted from `pytest.ini` and `.github/workflows/ci.yml`, **not run locally**):
   ```bash
   DJANGO_SETTINGS_MODULE=config.settings.test pytest -q
   ```

## Check

Predict what breaks if you mentally try these reversible experiments (think first!):
- **Break 1:** Remove `condition=models.Q(status="active")` from `uniq_active_subscription_per_user` -> Which test catches it?
- **Break 2:** Change `_scope(qs, user)` in `apps/analytics/selectors.py` to `return qs.filter(user=user)` -> Which test catches it?
- **Break 3:** Remove `old.revoke()` before `create_api_key()` in `rotate_api_key()` -> Which test catches it?

Answers: Break 1 is caught by `test_only_one_active_subscription_constraint` (and `test_upgrade_replaces_existing_active_subscription` if not canceled); Break 2 is caught by `test_system_overview_counts_other_users_requests` and `test_system_daily_chart_includes_other_users_requests` (great test design — returning just `200` wouldn't have caught it!); Break 3 is caught by `test_rotation_revokes_old_and_returns_new` on the Free plan (`max_api_keys=1`).

## Line by line

### Piece 1 — `pyproject.toml` & `pytest.ini`

<!-- source: pyproject.toml:1-14 -->
```toml
[tool.ruff]
line-length = 100
target-version = "py312"
exclude = ["migrations"]

[tool.ruff.lint]
select = ["E", "F", "I", "B", "UP", "W"]
ignore = ["E501"]

[tool.mypy]
python_version = "3.12"
strict_optional = true
ignore_missing_imports = true
exclude = ["migrations/"]
```

- **Lines 7–8:** Enables `ruff` rules for pycodestyle errors/warnings (`E`,`W`), Pyflakes (`F`), import sorting (`I`), bugbear (`B`), and pyupgrade (`UP`), while ignoring line-length complaints (`E501`).

<!-- source: pytest.ini:1-5 -->
```ini
[pytest]
DJANGO_SETTINGS_MODULE = config.settings.test
python_files = tests.py test_*.py *_tests.py
addopts = -ra --strict-markers --tb=short
testpaths = tests
```

- **Line 2:** Automatically points `pytest` at `config.settings.test` so you don't have to pass `DJANGO_SETTINGS_MODULE` every time.

### Piece 2 — `tests/conftest.py`

<!-- source: tests/conftest.py:1-39 -->
```python
"""Shared pytest fixtures."""
from __future__ import annotations

import pytest
from rest_framework.test import APIClient

from tests.factories import UserFactory


@pytest.fixture(autouse=True)
def _seed_plans(db):
    """Every test gets the canonical plans available."""
    from django.core.management import call_command

    call_command("seed_plans")


@pytest.fixture
def api_client() -> APIClient:
    return APIClient()


@pytest.fixture
def user(db):
    from apps.subscriptions.services import enroll_in_free_plan

    u = UserFactory(is_verified=True)
    enroll_in_free_plan(u)
    return u


@pytest.fixture
def auth_client(api_client, user) -> APIClient:
    """An APIClient pre-authenticated as `user` via JWT."""
    from rest_framework_simplejwt.tokens import RefreshToken

    refresh = RefreshToken.for_user(user)
    api_client.credentials(HTTP_AUTHORIZATION=f"Bearer {refresh.access_token}")
    return api_client
```

- **Lines 10–15:** `autouse=True` runs `seed_plans` automatically before **every** test inside its rolled-back DB transaction, so Free/Pro/Enterprise plans always exist without repeating setup.
- **Lines 33–39:** `RefreshToken.for_user(user)` mints a real JWT access token directly (fast — skips hitting `/auth/login/` in tests that aren't testing login!). Note it uses SimpleJWT's default `for_user`, so those test tokens won't contain custom claims from `CustomTokenObtainPairSerializer.get_token()`.

### Piece 3 — Representative factory, test, and CI snippets

<!-- source: tests/factories.py:85-101 -->
```python
class APIKeyFactory(DjangoModelFactory):
    """Creates an APIKey and stashes the plaintext on `_plaintext` for tests."""

    class Meta:
        model = APIKey

    user = factory.SubFactory(UserFactory)
    name = "test-key"

    @classmethod
    def _create(cls, model_class, *args, **kwargs):
        plaintext = generate_plaintext_key()
        kwargs["prefix"] = split_prefix(plaintext)
        kwargs["key_hash"] = compute_hash(plaintext)
        instance = super()._create(model_class, *args, **kwargs)
        instance._plaintext = plaintext  # type: ignore[attr-defined]
        return instance
```

- **Lines 94–101:** Because `APIKey` only persists `prefix` and `key_hash`, `APIKeyFactory` generates a real key, hashes it before saving, and attaches the raw key temporarily to `instance._plaintext` for test assertions. (Also see `PlanFactory` and `SubscriptionFactory` earlier in `tests/factories.py`.)

<!-- source: tests/test_common.py:28-41 -->
```python
class TestExceptionEnvelope:
    """Every API error must use the {error: {code, message, details}} envelope."""

    def test_404_envelope(self, api_client):
        resp = api_client.get("/api/v1/nonexistent-path/")
        assert resp.status_code == 404
        # DRF will produce a 404 for unmatched API paths only if routed; root URLconf
        # returns 404 from Django's resolver, which our handler doesn't wrap.
        # Hit a real DRF view that 404s to verify the envelope shape:
        resp = api_client.get("/api/v1/auth/sessions/00000000-0000-0000-0000-000000000000/revoke/")
        assert resp.status_code in {401, 403, 404, 405}
        body = resp.json()
        assert "error" in body
        assert "code" in body["error"]
```

<!-- source: tests/test_subscriptions.py:34-45 -->
```python
    def test_only_one_active_subscription_constraint(self):
        user = UserFactory()
        enroll_in_free_plan(user)
        # The partial unique constraint must reject a second active subscription.
        # Asserting IntegrityError specifically, so the test cannot pass on an
        # unrelated failure such as a typo raising AttributeError.
        with pytest.raises(IntegrityError):
            Subscription.objects.create(
                user=user,
                plan=user.subscriptions.first().plan,
                status=SubscriptionStatus.ACTIVE,
            )
```

<!-- source: tests/test_dashboard.py:83-91 -->
```python
    def test_system_overview_counts_other_users_requests(self, api_client, user):
        _seed_logs(user, 7)
        client, _ = self._staff_client(api_client)
        resp = client.get("/api/v1/dashboard/system/overview/")
        assert resp.status_code == 200
        body = resp.json()["data"]
        # The 7 logs belong to `user`, not to the staff member asking.
        assert body["usage"]["total_requests"] >= 7
        assert body["users_total"] >= 2
```

- **Look how intentional those three tests are:** `test_404_envelope` explicitly documents the Django vs DRF 404 caveat; `test_only_one_active_subscription_constraint` catches `IntegrityError` specifically so a typo can't falsely pass; and `test_system_overview_counts_other_users_requests` seeds traffic for a *different* user so a broken `_scope()` filter fails loudly!

<!-- source: .github/workflows/ci.yml:1-47 -->
```yaml
name: CI

on:
  push:
    branches: [main]
  pull_request:
  workflow_dispatch:

permissions:
  contents: read

concurrency:
  group: ${{ github.workflow }}-${{ github.ref }}
  cancel-in-progress: true

env:
  PYTHON_VERSION: "3.12"
  DJANGO_SETTINGS_MODULE: config.settings.test

jobs:
  lint:
    name: Lint and static checks
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - uses: actions/setup-python@v5
        with:
          python-version: ${{ env.PYTHON_VERSION }}
          cache: pip
      - run: pip install -r requirements/development.txt
      - name: ruff
        run: ruff check --output-format=github .
      - name: Django system checks
        run: python manage.py check

  migrations:
    name: Migration consistency
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - uses: actions/setup-python@v5
        with:
          python-version: ${{ env.PYTHON_VERSION }}
          cache: pip
      - run: pip install -r requirements/development.txt
      - name: No missing migrations
        run: python manage.py makemigrations --check --dry-run
```

- **Lines 12–14:** `cancel-in-progress: true` cancels stale CI runs when you push a quick fix to the same branch, saving runner minutes. (The remaining `test`, `secrets`, and `docker` jobs sit in lines 49–107 of `.github/workflows/ci.yml`.)

## If it didn't work

| You see | It means | Fix |
|---|---|---|
| `pytest` fails with `connection refused` on port `5432` | CI and `test.py` expect real PostgreSQL (not SQLite!). | Start PostgreSQL (`docker compose up -d postgres`) or set `POSTGRES_HOST`/`POSTGRES_PORT` in `.env`. |
| `pytest` doesn't run locally in this repo | `pytest` and project deps aren't installed yet. | Install `requirements/development.txt` inside a Python 3.12 `.venv`, or run `make test` via Docker. |
| Changing a view breaks `test_dashboard.py` even though you only hit `overview/` once | Middleware logs requests, and comments note `>= 3` / `>= 10`. | Remember `RequestAnalyticsMiddleware` logs *after* the response completes, so counts stay accurate across sequential requests. |

## Quiz

1. Why does CI run `pytest` against a real `postgres:16-alpine` service instead of SQLite in memory?
2. Why does `tests/conftest.py` run `seed_plans` with `autouse=True`?
3. Look at `TestSystemDashboard.test_system_overview_counts_other_users_requests`. Why is asserting `total_requests >= 7` using *another* user's logs much stronger than just asserting `status_code == 200`?

---

**Previous:** [7.2 · Production topology and security](02-production-topology-and-security.md) · **Next:** [7.4 · Capstone: end-to-end and next steps](04-capstone-end-to-end-and-next-steps.md)

<details><summary>Quiz answers</summary>

1. Features like PostgreSQL partial unique constraints (`uniq_active_subscription_per_user`), `psycopg 3` behavior, and `TruncDate` SQL can behave subtly differently on SQLite. Testing on the real database catches real production bugs.
2. Because `create_user` and nearly all subscription/API-key tests expect the canonical `free`, `pro`, and `enterprise` plans to exist. `autouse=True` seeds them automatically inside each test's transaction.
3. If someone accidentally broke `_scope(qs, None)` so it filtered to `request.user` (the staff member) instead of all users, a `status_code == 200` check would still pass! Checking that the staff user sees the *other* customer's 7 requests actually proves system-wide scoping works.

</details>
