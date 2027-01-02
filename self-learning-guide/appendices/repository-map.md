# Appendix A · Repository Map & Evidence Ledger

A single-page architectural cheat sheet covering every app, endpoint, database model, external boundary, verified evidence item, and docs-vs-code difference.

## 1. Apps and responsibilities

| App | Models / tables | Owns URLs? | Core responsibility |
|---|---|---|---|
| `apps/common/` | Abstract only (`UUIDModel`, `TimeStampedModel`, `BaseModel`) | No | Shared base models, crypto/IP utils, password validator, `DomainError` + exception handler, `success()`, pagination, RBAC permissions, plan throttle, request-ID + logging middleware |
| `apps/users/` | `User` (`users_user`) | Yes (`/api/v1/users/`) | Custom email-keyed UUID user, `UserManager`, `UserAdmin`, profile update, password change, staff user list, `signals.py` stub |
| `apps/authentication/` | `EmailVerificationToken` (`auth_email_verification_token`), `PasswordResetToken` (`auth_password_reset_token`), `UserSession` (`auth_user_session`) | Yes (`/api/v1/auth/`) | Registration, verification, JWT login/refresh/logout, custom JWT claims, password reset, session listing/revocation, Celery email tasks |
| `apps/subscriptions/` | `Plan` (`subscriptions_plan`), `Subscription` (`subscriptions_subscription`), `UsageQuota` (`subscriptions_usage_quota`) | Yes (`/api/v1/subscriptions/`) | Plans, `seed_plans` command, one-active-per-user constraint, subscribe/upgrade/downgrade/cancel, `F()` quota accounting, expiry sweep, plan context middleware, feature/sub permissions |
| `apps/api_keys/` | `APIKey` (`api_keys_api_key`) | Yes (`/api/v1/api-keys/`) | Prefixed `sk_live_` keys (SHA-256 hashed), `APIKeyAuthentication` DRF class, OpenAPI scheme extension, plan-capped creation, revoke, atomic rotate |
| `apps/analytics/` | `RequestLog` (`analytics_request_log`), `DailyUsage` (`analytics_daily_usage`) | No | Post-view logging + quota accounting middleware, aggregation selectors (`_scope`, `usage_summary`, `daily_chart`, `monthly_chart`, `recent_requests`, `rollup_daily_usage`), nightly rollup task |
| `apps/dashboard/` | None | Yes (`/api/v1/dashboard/`) | Read-only composition layer: 5 user-scoped endpoints + 3 staff-only `/system/` endpoints + OpenAPI response serializers |

## 2. Database tables at a glance (PostgreSQL)

```text
users_user (UUID PK, unique email, role, is_verified)
 ├── 1:N  auth_email_verification_token (hashed, 24h TTL, one-shot)
 ├── 1:N  auth_password_reset_token     (hashed, 1h TTL, one-shot)
 ├── 1:N  auth_user_session             (refresh_jti, revoked_at)
 ├── 1:N  api_keys_api_key              (prefix, unique key_hash, revoked_at)
 ├── 1:N  subscriptions_subscription ── N:1  subscriptions_plan (slug, features JSON)
 │          └── 1:N  subscriptions_usage_quota (unique subscription+period_start, F() count)
 ├── 1:N  analytics_request_log         (SET_NULL user/api_key, append-only)
 └── 1:N  analytics_daily_usage         (unique user+date rollup)
```

*Partial unique index:* `subscriptions_subscription` allows many `canceled`/`expired` rows per user, but at most one `status='active'` row (`uniq_active_subscription_per_user`).

## 3. Complete URL map

| Prefix / Path | Method(s) | Permission | Handler |
|---|---|---|---|
| `/health/` | `GET` | Public | `config.urls.health` |
| `/admin/` | Various | Django admin | `admin.site.urls` |
| `/api/schema/`, `/api/docs/`, `/api/redoc/` | `GET` | Public | `drf_spectacular.views.*` |
| `/api/v1/auth/register/` | `POST` | `AllowAny` | `RegisterView` |
| `/api/v1/auth/login/` | `POST` | `AllowAny` | `LoginView` |
| `/api/v1/auth/token/refresh/` | `POST` | `AllowAny` | `RefreshView` |
| `/api/v1/auth/logout/` | `POST` | `IsAuthenticated` | `LogoutView` |
| `/api/v1/auth/verify-email/` | `POST` | `AllowAny` | `VerifyEmailView` |
| `/api/v1/auth/resend-verification/` | `POST` | `AllowAny` | `ResendVerificationView` |
| `/api/v1/auth/password/reset/` | `POST` | `AllowAny` | `PasswordResetRequestView` |
| `/api/v1/auth/password/reset/confirm/` | `POST` | `AllowAny` | `PasswordResetConfirmView` |
| `/api/v1/auth/sessions/` | `GET` | `IsAuthenticated` | `SessionListView` |
| `/api/v1/auth/sessions/<uuid:session_id>/revoke/` | `POST` | `IsAuthenticated` | `SessionRevokeView` |
| `/api/v1/users/me/` | `GET`, `PATCH` | `IsAuthenticated` | `MeView` |
| `/api/v1/users/me/change-password/` | `POST` | `IsAuthenticated` | `ChangePasswordView` |
| `/api/v1/users/` | `GET` | `IsStaffOrAbove` | `UserListView` |
| `/api/v1/subscriptions/plans/` | `GET` | Public (`[]`) | `PlanListView` |
| `/api/v1/subscriptions/me/` | `GET` | `IsAuthenticated` | `MySubscriptionView` |
| `/api/v1/subscriptions/subscribe/` | `POST` | `IsAuthenticated` | `SubscribeView` |
| `/api/v1/subscriptions/cancel/` | `POST` | `IsAuthenticated` | `CancelSubscriptionView` |
| `/api/v1/api-keys/` | `GET`, `POST` | `IsAuthenticated` | `APIKeyListCreateView` |
| `/api/v1/api-keys/<uuid:key_id>/revoke/` | `POST` | `IsAuthenticated` | `APIKeyRevokeView` |
| `/api/v1/api-keys/<uuid:key_id>/rotate/` | `POST` | `IsAuthenticated` | `APIKeyRotateView` |
| `/api/v1/dashboard/overview/` | `GET` | `IsAuthenticated` | `OverviewView` |
| `/api/v1/dashboard/usage/summary/` | `GET` | `IsAuthenticated` | `UsageSummaryView` |
| `/api/v1/dashboard/usage/daily/` | `GET` | `IsAuthenticated` | `DailyUsageChartView` |
| `/api/v1/dashboard/usage/monthly/` | `GET` | `IsAuthenticated` | `MonthlyUsageChartView` |
| `/api/v1/dashboard/requests/recent/` | `GET` | `IsAuthenticated` | `RecentRequestsView` |
| `/api/v1/dashboard/system/overview/` | `GET` | `IsStaffOrAbove` | `SystemOverviewView` |
| `/api/v1/dashboard/system/usage/daily/` | `GET` | `IsStaffOrAbove` | `SystemDailyChartView` |
| `/api/v1/dashboard/system/usage/monthly/` | `GET` | `IsStaffOrAbove` | `SystemMonthlyChartView` |

## 4. External boundaries

| External system | Configured in | Failure behavior | Needed for local static reading? |
|---|---|---|---|
| PostgreSQL 16 | `config/settings/base.py:121-134` (`POSTGRES_*`) | Required for app startup, migrations, and `pytest` | No |
| Redis 7 | `REDIS_URL` (DB 0 cache), `CELERY_BROKER_URL` (DB 1 broker) | Cache swallows errors (`IGNORE_EXCEPTIONS = True`); broker required for async `.delay()` | No |
| SMTP / MailHog | `EMAIL_*` settings | `fail_silently=False`; Celery retries up to 5× with exponential backoff | No |
| Sentry | `SENTRY_DSN` in `config/settings/production.py` | Only initialized if non-empty | No |
| Nginx | `nginx/nginx.conf` + `docker-compose.prod.yml` | Proxies port `80` to `web:8001` | No |

## 5. Docs vs repository differences

| Claim in docs/comments | Reality in code |
|---|---|
| `project_structure.txt` lists `apps/users/permissions.py`, `apps/analytics/services.py`, `static/` | None of those exist; misses `apps/api_keys/schema.py`, `templates/emails/*.txt`, `tests/test_common.py`, `.github/workflows/ci.yml`, `Makefile`, `docs/screenshots/`. |
| `README.md` links to `LICENSE` | No `LICENSE` file in repository root. |
| `README.md` API tour lists 5 dashboard routes | `apps/dashboard/urls.py` has 8 routes (adds 3 `/system/` staff endpoints). |
| `README.md` says dashboard queries hit `DailyUsage` | Only `monthly_chart()` reads `DailyUsage`; the other 3 selectors read `RequestLog`. |
| `.env.example` defines `CELERY_RESULT_BACKEND=redis://redis:6379/2` | `config/settings/base.py:271` hardcodes `CELERY_RESULT_BACKEND = "django-db"`. |
| `apps/api_keys/views.py:1` docstring says JWT-only | Views do not override `authentication_classes`, so `APIKeyAuthentication` is accepted too. |
| `apps/subscriptions/permissions.py:20` says `HasFeature('api_keys')` | Actual factory method is `HasFeature.with_key("api_keys")`. |
| `scripts/entrypoint.sh:2` says "Wait for Postgres and Redis" | Only polls Postgres (`pg_isready`). |

## 6. Concept → How this repo implements it

| Concept | Usual tutorial pattern | How this repo actually does it | Where to look |
|---|---|---|---|
| **Serializers** | `ModelSerializer` calling `.save()` | Four styles, zero `.save()`: read-only `ModelSerializer`, input-only `Serializer`, docs-only `Serializer`, subclassed JWT serializer | Lesson [4.2](../04-users-and-auth/02-user-selectors-services-and-endpoints.md), `apps/*/serializers.py`, `apps/authentication/tokens.py` |
| **Views** | DRF `ViewSet` + router | Plain `APIView` subclasses returning `success(...)` (except paginated `UserListView` and SimpleJWT `RefreshView`) | `apps/*/views.py` |
| **Services vs Selectors** | Business logic inside views or models | Writes + `@transaction.atomic` live in `services.py`; complex reads live in `selectors.py` (tiny reads stay in views) | `apps/*/services.py`, `apps/*/selectors.py` |
| **Settings** | One `settings.py` file | Split into `base.py`, `development.py`, `production.py`, `test.py`; env vars read at import time | Lesson [2.1](../02-config-and-runtime/01-entrypoints-and-settings-split.md), `config/settings/*.py` |
| **Authentication** | Session cookies or JWT only | `JWTAuthentication` then `APIKeyAuthentication` (returns `(user, api_key)` or `None` to fall through) | Lesson [5.3](../05-subscriptions-and-api-keys/03-api-keys-model-and-drf-auth.md), `apps/api_keys/authentication.py` |
| **Permissions** | Checking `is_staff` / inline `if` checks | `IsStaffOrAbove` checks custom `user.role`; `HasFeature.with_key()` builds a class dynamically; views filter ownership in queries | Lesson [3.3](../03-common-building-blocks/03-permissions-throttling-and-middleware.md), [5.2](../05-subscriptions-and-api-keys/02-subscription-services-middleware-and-api.md) |
| **Throttling** | One global `user` rate | `PlanScopedUserThrottle` picks `plan_free`/`plan_pro`/`plan_enterprise` (falls back to `free` on JWT/API-key due to lazy auth!) | Lesson [3.3](../03-common-building-blocks/03-permissions-throttling-and-middleware.md), `apps/common/throttling.py` |
| **Exceptions** | Ad-hoc `Response({"detail": ...})` | `DomainError` subclasses + single `custom_exception_handler` envelope (unmatched URL 404s bypass DRF) | Lesson [3.2](../03-common-building-blocks/02-exceptions-responses-and-pagination.md), `apps/common/exceptions.py` |
| **Middleware** | Simple pre-processing hooks | 4 nested custom classes; `contextvars` carries `request_id`; reverse return order causes `response_ms=0` bug | Lesson [3.3](../03-common-building-blocks/03-permissions-throttling-and-middleware.md), [6.1](../06-analytics-and-dashboard/01-request-logging-middleware-and-models.md) |
| **Quotas & concurrency** | `obj.count += 1; obj.save()` | PostgreSQL partial unique constraint + `select_for_update()` (key rotate) + `F("requests_used") + 1` atomic increment | Lesson [5.1](../05-subscriptions-and-api-keys/01-plans-subscriptions-and-quotas.md), [5.2](../05-subscriptions-and-api-keys/02-subscription-services-middleware-and-api.md), [5.4](../05-subscriptions-and-api-keys/04-api-key-lifecycle-and-endpoints.md) |
| **Celery tasks** | Static `CELERY_BEAT_SCHEDULE` | JSON-only args (`str(user.id)`, `target_date_iso`), 5× exponential email retry, `django-celery-beat` scheduled manually in `/admin/` | Lesson [7.1](../07-async-ops-testing-and-capstone/01-celery-tasks-and-email-templates.md), `apps/*/tasks.py` |
| **Tests** | `TestCase` on SQLite | `pytest` on real PostgreSQL 16 + `autouse` `seed_plans` + `factory-boy` (`APIKeyFactory._plaintext`) | Lesson [7.3](../07-async-ops-testing-and-capstone/03-tests-factories-and-ci.md), `tests/*.py` |

## 7. Synthesized evidence ledger

| ID | Claim | Evidence (`path:lines`) | Status | Lesson |
|---|---|---|---|---|
| E1 | Entrypoints & settings split | `manage.py:1-21`, `config/wsgi.py:1-10`, `config/asgi.py:1-10`, `config/celery.py:1-23`, `config/settings/base.py:1-348` | verified (static) | 2.1 |
| E2 | Middleware order causes `response_ms=0` | `config/settings/base.py:94-97`, `apps/common/middleware.py:74`, `apps/analytics/middleware.py:58` | verified (static) | 6.1 |
| E3 | `SubscriptionContextMiddleware` runs before DRF auth | `config/settings/base.py:90,97`, `apps/subscriptions/middleware.py:24-31`, `apps/common/throttling.py:36-40` | verified (static) | 3.3, 5.2 |
| E4 | Partial unique constraint on active subscriptions | `apps/subscriptions/models.py:83-87`, `apps/subscriptions/migrations/0002_initial.py:36-39` | verified (static) | 5.1 |
| E5 | `request.auth` carries `APIKey` into Django middleware | `apps/api_keys/authentication.py:49`, `apps/analytics/middleware.py:50` | unverified (runtime not executed) | 5.3, 6.1 |
| E6 | Test suite passes on PostgreSQL 16 | `tests/*.py` (49 tests counted), `.github/workflows/ci.yml:47-77` | partially verified (read; `pytest`/Postgres unavailable locally) | 7.3 |
| E7 | Production TLS redirect & static volume caveats | `config/settings/production.py:14-15`, `nginx/nginx.conf:5-26`, `docker-compose.prod.yml:17-74` | verified (static) | 7.2 |
