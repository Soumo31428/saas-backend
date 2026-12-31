# Architecture Map

Grounded structural map of `saas-backend-api`. Every box, boundary, and arrow corresponds to files verified in this repository.

## Layering inside each bounded-context app

The repository separates HTTP concerns from business logic and database reads:

```text
HTTP Request
   │
   ▼
config/urls.py  ──►  apps/<app>/urls.py  ──►  apps/<app>/views.py (HTTP + OpenAPI)
                                                      │
                                                      ├──► apps/<app>/serializers.py (validation & shaping)
                                                      ├──► apps/<app>/services.py    (transactions, rules, DomainError)
                                                      │         ├──► apps/<app>/selectors.py (read queries)
                                                      │         ├──► apps/<app>/models.py    (ORM schema & constraints)
                                                      │         └──► apps/<app>/tasks.py     (@shared_task -> Celery)
                                                      └──► apps/<app>/selectors.py (direct read-only views)
```

Not every app has every file — each module only contains the layers it uses:

| App | Models | Selectors | Services | Tasks | Middleware | Permissions | Views / URLs |
|---|---|---|---|---|---|---|---|
| `apps.common` | abstract bases (`UUIDModel`, `TimeStampedModel`, `BaseModel`) | — | — | — | `RequestIDMiddleware`, `RequestLoggingMiddleware` | `IsAuthenticatedAndVerified`, `IsAdmin`, `IsStaffOrAbove`, `IsOwner`, `ReadOnly` | — |
| `apps.users` | `User`, `UserRole` | `get_user_by_email`, `get_active_user_by_id` | `create_user`, `update_profile`, `change_password` | — | — | — | `MeView`, `ChangePasswordView`, `UserListView` |
| `apps.authentication` | `EmailVerificationToken`, `PasswordResetToken`, `UserSession` | — | `register_user`, `issue_verification_token`, `verify_email`, `resend_verification`, `request_password_reset`, `confirm_password_reset`, `record_session`, `logout`, `revoke_session` | `send_verification_email`, `send_password_reset_email` | — | — | 10 endpoints under `/api/v1/auth/` |
| `apps.subscriptions` | `Plan`, `PlanSlug`, `Subscription`, `SubscriptionStatus`, `UsageQuota` | `get_active_subscription`, `get_current_quota`, `get_plan_by_slug` | `enroll_in_free_plan`, `subscribe`, `upgrade`, `downgrade`, `cancel`, `record_request`, `expire_due_subscriptions`, `has_feature` | `expire_due_subscriptions_task` | `SubscriptionContextMiddleware` | `HasActiveSubscription`, `HasFeature` | 4 endpoints under `/api/v1/subscriptions/` |
| `apps.api_keys` | `APIKey` | — | `IssuedKey`, `create_api_key`, `revoke_api_key`, `rotate_api_key` | — | — | — | 3 endpoints under `/api/v1/api-keys/` + `APIKeyAuthentication` + `APIKeyAuthScheme` |
| `apps.analytics` | `RequestLog`, `DailyUsage` | `_scope`, `usage_summary`, `daily_chart`, `monthly_chart`, `recent_requests`, `rollup_daily_usage` | — | `rollup_daily_usage_task` | `RequestAnalyticsMiddleware` | — | — |
| `apps.dashboard` | — | — | — | — | — | — | 5 user endpoints + 3 staff endpoints under `/api/v1/dashboard/` |

## Cross-app dependency graph

```mermaid
flowchart TD
    config["config/ (settings, urls, celery, wsgi, asgi)"]
    common["apps.common"]
    users["apps.users"]
    auth["apps.authentication"]
    subs["apps.subscriptions"]
    keys["apps.api_keys"]
    analytics["apps.analytics"]
    dashboard["apps.dashboard"]

    config --> common
    config --> auth
    config --> users
    config --> subs
    config --> keys
    config --> analytics
    config --> dashboard

    users --> common
    users -. "lazy import in create_user()" .-> subs

    auth --> common
    auth --> users

    subs --> common

    keys --> common
    keys --> subs

    analytics --> common
    analytics -. "lazy import in _record()" .-> keys
    analytics -. "lazy import in _record()" .-> subs

    dashboard --> common
    dashboard --> users
    dashboard --> subs
    dashboard --> keys
    dashboard --> analytics
```

Dashed arrows represent local/lazy imports used to avoid circular imports at module load time:
- `apps/users/services.py`: `create_user()` imports `enroll_in_free_plan` from `apps.subscriptions.services`.
- `apps/analytics/middleware.py`: `_record()` imports `RequestLog`, `APIKey`, and `record_request`.

## Runtime topology

### Development (`docker-compose.yml`)
- `web` (`python manage.py runserver 0.0.0.0:8001`, `RUN_MIGRATIONS=true`) → PostgreSQL 16 + Redis 7.
- `worker` (`celery -A config worker --loglevel=info`) → Redis broker + PostgreSQL.
- `beat` (`celery -A config beat ... --scheduler django_celery_beat.schedulers:DatabaseScheduler`) → Redis + PostgreSQL.
- `mailhog` captures SMTP on port `1025`, UI on port `8025`.

### Production (`docker-compose.prod.yml`)
- `nginx` (`nginx:1.27-alpine`, port `80`) proxies `/` to `web:8001` (`nginx/nginx.conf`).
- `web` (`scripts/start-prod.sh`: Gunicorn `gthread`, `DJANGO_SETTINGS_MODULE=config.settings.production`, `RUN_MIGRATIONS=true`, `COLLECT_STATIC=true`).
- `worker` (`--concurrency=4`) and `beat` share the same image with `REQUIREMENTS=production`.
- `sentry-sdk` initialized in `config/settings/production.py` when `SENTRY_DSN` is non-empty.

## Important verified subtleties

Keep these in mind when tracing the codebase (details and citations in [open-questions.md](open-questions.md)):

1. **DRF lazy auth vs. Django middleware:** `SubscriptionContextMiddleware` runs before DRF view authentication, so pure JWT/API-key requests have `request.user` as `AnonymousUser` when that middleware runs. `PlanScopedUserThrottle` therefore defaults to `"free"` unless Django session auth is present.
2. **Post-response quota accounting:** `RequestAnalyticsMiddleware` calls `record_request(user)` *after* the view returns and swallows exceptions, so quota tracking does not block requests before execution.
3. **Celery result backend:** `.env.example` defines `CELERY_RESULT_BACKEND=redis://redis:6379/2`, but `config/settings/base.py` hardcodes `CELERY_RESULT_BACKEND = "django-db"`.
4. **Staff dashboard endpoints:** `apps/dashboard/urls.py` exposes 3 staff-only endpoints (`/system/overview/`, `/system/usage/daily/`, `/system/usage/monthly/`) beyond the 5 listed in the root `README.md`.
5. **Session revocation vs. JWT blacklist:** `apps/authentication/services.py` blacklists the refresh token in `logout()`, whereas `revoke_session()` only marks `UserSession.revoked_at`.
6. **API key management auth:** `apps/api_keys/views.py` documents JWT-only access, but no view overrides `authentication_classes`, so `APIKeyAuthentication` remains enabled via DRF defaults.
