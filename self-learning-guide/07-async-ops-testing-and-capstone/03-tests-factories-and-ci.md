# 7.3 · Tests, Factories, and CI Pipeline

**Time:** 35 min · **Before this:** [7.2 · Production Topology and Security](02-production-topology-and-security.md) · **Part:** [Part 7](README.md)

**You will learn:**
- How `pytest.ini`, `conftest.py` **fixtures**, and `factory-boy` **factories** structure the test suite
- What each of the 5 test files *actually* proves—including a subtle surprise in `test_common.py`!
- How all 5 jobs in `.github/workflows/ci.yml` protect `main` (and what `.gitleaks.toml` allowlists)
- Which parts of the codebase currently have **zero** direct test coverage

## Read

`pytest` runs automatically using `pytest.ini` (which points `DJANGO_SETTINGS_MODULE` to `config.settings.test` and searches `tests/`).

- **Fixtures (`tests/conftest.py`)**: reusable setup functions injected into tests by parameter name. `_seed_plans` has `autouse=True`, so *every* test starts with Free, Pro, and Enterprise plans in PostgreSQL!
- **Factories (`tests/factories.py`)**: `factory-boy` blueprints (`UserFactory`, `AdminUserFactory`, `PlanFactory`, `SubscriptionFactory`, `APIKeyFactory`) so tests build valid records in one line. Notice `APIKeyFactory._create` stashes the generated plaintext on `instance._plaintext` because the database never saves it!

### What the existing tests prove (verification table)

*(Note: none of these tests were executed in this session because `pytest` and PostgreSQL/Docker are unavailable locally. Run `docker compose exec web pytest` or `DJANGO_SETTINGS_MODULE=config.settings.test pytest` once your environment is ready.)*

| Location | Key checks | What it proves |
| --- | --- | --- |
| `tests/test_common.py` | `TestUtils`, `TestExceptionEnvelope.test_404_envelope` | Token uniqueness, SHA-256 determinism, constant-time compare, error envelope on **401** *(surprise: sends unauthenticated `GET` to a `POST`-only endpoint, so it actually tests `401`, not `404`!)* |
| `tests/test_authentication.py` | `TestRegistration`, `TestEmailVerification`, `TestLogin`, `TestLogout`, `TestPasswordReset` | Signup creates Free sub + sends email; duplicate email → `409`; weak password → `400`; one-shot verify token; unverified login → `401`; logout blacklists + revokes session; silent unknown-email reset; password confirm updates hash |
| `tests/test_subscriptions.py` | `TestEnrollment`, `TestSubscribe`, `TestCancel`, `TestExpiry`, `TestUsageQuota`, `TestSubscriptionAPI` | Partial unique constraint raises `IntegrityError`; subscribe replaces active sub; cancel downgrades to Free; expiry sweeps overdue Pro sub; `record_request` increments & raises `QuotaExceeded`; public plans endpoint |
| `tests/test_api_keys.py` | `TestAPIKeyCreation`, `TestAPIKeyAuth`, `TestAPIKeyRotation` | Plaintext returned once; Free 1-key limit (`403`); Pro allows multiple; `X-API-Key` authenticates `/users/me/`; invalid/revoked key → `401`; rotation revokes old & issues new |
| `tests/test_dashboard.py` | `TestDashboardOverview`, `TestUsageSummary`, `TestDailyChart`, `TestRecentRequests`, `TestSystemDashboard` | User overview includes middleware-logged GET; summary counts/errors; zero-filled 7-day window; recent limit=10; staff sees other users' traffic; customer → `403`, anonymous → `401` on all 3 system routes |

### Honest test-coverage gaps (not currently tested directly)

- `apps/common/throttling.py` (`PlanScopedUserThrottle` — disabled in `test.py`!)
- `apps/subscriptions/middleware.py`, `apps/subscriptions/permissions.py` (`HasActiveSubscription`, `HasFeature`)
- `apps/common/middleware.py` (`RequestIDMiddleware`, `RequestLoggingMiddleware`) and `RequestLog.response_ms`
- `apps/analytics/selectors.py`: `rollup_daily_usage` and `monthly_chart` with actual `DailyUsage` rows
- `apps/analytics/tasks.py` and `apps/subscriptions/tasks.py`
- `apps/users/views.py` (`MeView`, `ChangePasswordView`, `UserListView`)
- `apps/authentication/views.py` (`RefreshView`, `ResendVerificationView`, `SessionListView`, `SessionRevokeView`)
- `apps/api_keys/views.py` (`APIKeyRevokeView`) and `Authorization: Api-Key` header format

### Five CI jobs in `.github/workflows/ci.yml`

1. **`lint`**: runs `ruff check` (`pyproject.toml` config) and `python manage.py check`.
2. **`migrations`**: runs `python manage.py makemigrations --check --dry-run` (fails if models changed without a migration!).
3. **`test`**: spins up PostgreSQL 16 service container, runs `migrate --noinput` and `pytest -q`.
4. **`secrets`**: runs pinned `gitleaks` `8.24.3` with `.gitleaks.toml` (allowlisting only the literal fake test key `sk_live_totallyfake` from `test_api_keys.py`).
5. **`docker`**: validates `docker-compose.yml` syntax and builds the `web` image.

## Do

1. Read `tests/conftest.py`, `tests/test_common.py`, and `tests/test_dashboard.py` (selected pieces below), plus `pytest.ini`, `pyproject.toml`, and `.github/workflows/ci.yml`.
2. Safe **"break it mentally"** exercise: suppose someone edits `apps/analytics/selectors.py:25` from `return qs if user is None else qs.filter(user=user)` to `return qs.filter(user=user)`. Which test in `tests/test_dashboard.py` catches that bug immediately?
3. Also notice in `tests/test_common.py:32-39`: read the comment explaining why line 37 switches from `/api/v1/nonexistent-path/` to the session-revoke route!

## Check

- Changing `_scope` to `qs.filter(user=user)` makes `TestSystemDashboard.test_system_overview_counts_other_users_requests` and `test_system_daily_chart_includes_other_users_requests` fail (because `user=None` matches zero rows belonging to `user`, returning `0` instead of `>= 7` and `>= 4`!).
- Notice `test_common.py:37` runs `assert resp.status_code in {401, 403, 404, 405}` without authenticating—so it passes on `401`, leaving `404` error-envelope formatting untested there.

## Line by line

### Piece 1: `tests/conftest.py`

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

- **Lines 10–15** · `autouse=True` ensures `seed_plans` runs automatically before every test without repeating the fixture name (each test runs inside a rolled-back DB transaction courtesy of `pytest-django`).
- **Lines 32–39** · Builds a real SimpleJWT access token and attaches `Authorization: Bearer ...` so tests exercise the real auth path.

### Piece 2: `tests/test_common.py` (error envelope check)

<!-- source: tests/test_common.py:27-41 -->
```python
@pytest.mark.django_db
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

- **Lines 32–33** · Proves unmatched URLs return `404` (from Django, unwrapped).
- **Lines 37–41** · Because `api_client` is unauthenticated and `SessionRevokeView` requires `IsAuthenticated` (and only handles `POST`), DRF rejects it with `401`—satisfying the loose `{401, 403, 404, 405}` assertion!

### Piece 3: `.github/workflows/ci.yml` (`migrations` & `test` jobs)

<!-- source: .github/workflows/ci.yml:36-78 -->
```yaml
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

  test:
    name: Tests (PostgreSQL)
    runs-on: ubuntu-latest
    services:
      # Matches the defaults in config/settings/test.py, so the suite needs no
      # configuration here. If this block and those defaults ever disagree, the
      # job fails loudly rather than testing something unintended.
      postgres:
        image: postgres:16-alpine
        env:
          POSTGRES_DB: saas_db
          POSTGRES_USER: saas_user
          POSTGRES_PASSWORD: saas_password
        ports: ["5432:5432"]
        options: >-
          --health-cmd "pg_isready -U saas_user"
          --health-interval 5s
          --health-timeout 5s
          --health-retries 12
    steps:
      - uses: actions/checkout@v4
      - uses: actions/setup-python@v5
        with:
          python-version: ${{ env.PYTHON_VERSION }}
          cache: pip
      - run: pip install -r requirements/development.txt
      - name: Apply migrations
        run: python manage.py migrate --noinput
      - name: Run test suite
        run: pytest -q
```

- **Line 43** · `--check --dry-run` exits non-zero if someone edited `models.py` and forgot to generate a migration—without modifying files in CI.
- **Line 48–63** · Uses real PostgreSQL 16 (not SQLite!) so partial unique constraints (`uniq_active_subscription_per_user`) and PostgreSQL-specific indexes are genuinely tested!

## If it didn't work

| You see | It means | Fix |
| --- | --- | --- |
| `pytest` fails to connect to `127.0.0.1:5432` | `config/settings/test.py` requires a running PostgreSQL server. | Start Postgres locally or run `docker compose exec web pytest`. |
| `gitleaks` flags a test dummy key you added starting with `sk_live_` | `.gitleaks.toml` only allowlists the single literal `sk_live_totallyfake`. | Reuse that exact dummy value in negative tests rather than widening the allowlist. |

## Quiz

1. Why does CI run `pytest` against PostgreSQL 16 instead of an in-memory SQLite database?
2. What does `tests/conftest.py`'s `_seed_plans` fixture save every test from repeating?
3. Why did `tests/test_common.py:37` catch an authentication error (`401`) instead of an actual `404`?

---

**Previous:** [7.2 · Production Topology and Security](02-production-topology-and-security.md) · **Next:** [7.4 · Capstone: Full System and Next Steps](04-capstone-end-to-end-and-next-steps.md)

<details><summary>Quiz answers</summary>

1. Features like PostgreSQL's partial unique constraints, UUID/IP field behaviors, and `select_for_update()` locking behave differently (or aren't supported identically) in SQLite. Testing on PostgreSQL 16 catches real production database errors.
2. It runs `seed_plans` automatically (`autouse=True`) before every test so `free`, `pro`, and `enterprise` plans always exist in the test DB.
3. It sends an unauthenticated `GET` to `/api/v1/auth/sessions/0000.../revoke/`, which requires `IsAuthenticated` and only defines `post()`. DRF stops it at `401` before reaching the view's `404` lookup—and the assertion accepts `{401, 403, 404, 405}`.

</details>
