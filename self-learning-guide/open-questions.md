# Open Questions & Verified Discrepancies

Real code-vs-doc mismatches and subtle behaviors found during static inspection. Items are confirmed from source files; anything requiring runtime execution is marked `Needs verification`.

## Confirmed discrepancies (code vs. docs/comments)

1. **`CELERY_RESULT_BACKEND` setting ignored:**
   - `.env.example` defines `CELERY_RESULT_BACKEND=redis://redis:6379/2`, and `config/settings/test.py` sets `CELERY_RESULT_BACKEND="cache+memory://"`.
   - `config/settings/base.py` hardcodes `CELERY_RESULT_BACKEND = "django-db"` (using `django_celery_results`), without calling `env("CELERY_RESULT_BACKEND")`.
2. **Staff dashboard endpoints omitted from root README:**
   - Root `README.md` lists 5 dashboard endpoints.
   - `apps/dashboard/urls.py` and `apps/dashboard/views.py` also define 3 staff-only endpoints: `/api/v1/dashboard/system/overview/`, `/api/v1/dashboard/system/usage/daily/`, and `/api/v1/dashboard/system/usage/monthly/`.
3. **API-key management docstring vs. runtime auth classes:**
   - `apps/api_keys/views.py` docstring states: `(JWT-authenticated; not API-key authenticated)`.
   - None of `APIKeyListCreateView`, `APIKeyRevokeView`, or `APIKeyRotateView` overrides `authentication_classes`, so they inherit `DEFAULT_AUTHENTICATION_CLASSES` (which includes `APIKeyAuthentication`).
4. **`HasFeature` docstring vs. implementation:**
   - `apps/subscriptions/permissions.py` docstring shows `permission_classes = [HasFeature('api_keys')]` on the first line, then corrects it to `HasFeature.with_key("api_keys")`. The class does not define `__init__`, so only `with_key()` works. Neither `HasActiveSubscription` nor `HasFeature` is currently attached to any view.
5. **Analytics middleware skip path vs. root URLconf:**
   - `apps/analytics/middleware.py` checks `request.path.startswith("/api/v1/") and request.path.endswith(("/schema/", "/docs/", "/redoc/"))`.
   - In `config/urls.py`, those OpenAPI endpoints are mounted at `/api/schema/`, `/api/docs/`, and `/api/redoc/` (already excluded by `API_PREFIXES = ("/api/v1/",)`).
6. **`revoke_session()` does not blacklist the JWT refresh token:**
   - `apps/authentication/services.py`: `logout()` calls `token.blacklist()` and `session.revoke()`.
   - `revoke_session()` only calls `session.revoke()`, so the revoked session's refresh token remains valid until expiry or rotation unless also blacklisted.
7. **`User.is_staff` vs. `User.role` in permissions:**
   - `apps/common/permissions.py` checks `user.role` (`"admin"` or `"staff"`), not Django's boolean `user.is_staff` flag.
   - `apps/users/managers.py` sets `role="admin"` in `create_superuser()`, while `User.is_staff` governs Django admin access.
8. **`monthly_chart()` 31-day approximation:**
   - `apps/analytics/selectors.py` computes `earliest = (today.replace(day=1) - timedelta(days=31 * (months - 1))).replace(day=1)`, which can shift back slightly further than exact calendar months when shorter months (e.g., February) fall in the range.
9. **Nginx static/media volumes in `docker-compose.prod.yml`:**
   - `nginx/nginx.conf` configures `alias /app/staticfiles/` and `alias /app/media/`.
   - `docker-compose.prod.yml` does not mount shared static/media volumes into the `nginx` container; static files are served by `WhiteNoiseMiddleware` inside `web` (`config/settings/production.py`).
10. **Middleware ordering leaves `request._duration_ms` unset when `RequestAnalyticsMiddleware` runs:**
   - In `config/settings/base.py`, `RequestLoggingMiddleware` is listed *before* `RequestAnalyticsMiddleware`.
   - On response exit, `RequestAnalyticsMiddleware._record()` executes *first* and reads `getattr(request, "_duration_ms", 0)`, before `RequestLoggingMiddleware` sets `request._duration_ms = duration_ms`. As a result, `RequestLog.response_ms` defaults to `0`.
11. **`tests/test_dashboard.py` comment on in-flight request logging:**
   - Comments in `tests/test_dashboard.py` state that the current dashboard `GET` is included in `total_requests`, whereas `RequestAnalyticsMiddleware._record()` runs *after* the view returns its response. The test assertions use `>=` (`>= 3`, `>= 10`), so they pass regardless.

## Architectural behaviors worth verifying at runtime (`Needs verification`)

1. **`RequestAnalyticsMiddleware` with DRF `request.user` propagation (`Needs verification`):**
   - `RequestAnalyticsMiddleware` runs in Django `MIDDLEWARE` and inspects `request.user` and `request.auth` *after* `self.get_response(request)` returns.
   - `tests/test_dashboard.py` comments that dashboard `GET` requests are logged by middleware (`assert body["usage"]["total_requests"] >= 3`), implying `request.user` is populated during tests — verify at runtime with a real HTTP request through both `JWTAuthentication` and `APIKeyAuthentication` whether `request.auth` is also propagated onto Django's `HttpRequest` so `RequestLog.api_key` is populated.
2. **`PlanScopedUserThrottle` with JWT/API-key requests (`Needs verification`):**
   - Because `SubscriptionContextMiddleware` runs before DRF lazy authentication, `request.subscription_plan_slug` is expected to stay `"free"` (60/min) for pure JWT or API-key requests even for Pro/Enterprise users. `config/settings/test.py` disables throttling, so this is not covered by the current pytest suite.
3. **Celery beat schedules (`Needs verification`):**
   - No migration or management command seeds `django_celery_beat` periodic tasks for `subscriptions.expire_due_subscriptions` or `analytics.rollup_daily_usage`. Both `README.md` and `config/celery.py` indicate they are configured manually via Django admin.
4. **Unused `apps/common/permissions.py` classes and `apps/users/signals.py`:**
   - `IsAuthenticatedAndVerified`, `IsAdmin`, `IsOwner`, and `ReadOnly` are defined as reusable helpers but are not currently imported by any view. `apps/users/signals.py` contains only a placeholder comment.
5. **Quota enforcement vs. accounting (`Needs verification`):**
   - `apps/subscriptions/services.py` raises `QuotaExceeded` inside `record_request()`, but its only production caller (`RequestAnalyticsMiddleware._record`) catches and ignores exceptions after the response is already computed. Verify whether any future endpoint should enforce quotas before executing view logic.
6. **Project tests & `ruff`/`mypy` status (`Needs verification`):**
   - This guide is strictly documentation-only and did not execute `pytest`, `ruff`, `mypy`, or `manage.py check`. Run them locally or check GitHub Actions CI when you want runtime verification.
