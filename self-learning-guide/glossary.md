# Glossary

Project-specific vocabulary and code identifiers used across `saas-backend-api`.

| Term | Meaning in this repo | Source |
|---|---|---|
| **BaseModel** | Abstract Django model combining `UUIDModel` (UUID4 `id`) and `TimeStampedModel` (`created_at`, `updated_at`). | `apps/common/models.py` |
| **Bounded context** | Each folder under `apps/` owns one domain area (users, authentication, subscriptions, api_keys, analytics, dashboard) plus shared infrastructure (`common`). | `README.md`, `apps/` |
| **Constant-time compare** | `hmac.compare_digest` wrapper (`constant_time_compare`) used when comparing SHA-256 hashes of API keys to reduce timing side channels. | `apps/common/utils.py`, `apps/api_keys/authentication.py` |
| **DailyUsage** | Pre-aggregated rollup table keyed uniquely by `(user, date)` storing `request_count`, `error_count`, and `avg_response_ms`. Read by `monthly_chart`. | `apps/analytics/models.py` |
| **DatabaseScheduler** | `django_celery_beat.schedulers:DatabaseScheduler` stores periodic task schedules in Postgres so they can be edited in Django admin without redeploying. | `config/settings/base.py`, `docker-compose.yml` |
| **DomainError** | Base `APIException` subclass raised by service-layer code (`ValidationError`, `AuthenticationFailed`, `PermissionDenied`, `NotFound`, `Conflict`, `QuotaExceeded`, `ServiceUnavailable`). | `apps/common/exceptions.py` |
| **Error envelope** | Standard JSON shape `{"error": {"code", "message", "details"}}` emitted by `custom_exception_handler`. | `apps/common/exception_handler.py` |
| **IssuedKey** | Dataclass holding the one-time `plaintext` API key alongside the saved `APIKey` model instance. | `apps/api_keys/services.py` |
| **JTI** | JWT ID claim (`refresh_token["jti"]`) stored in `UserSession.refresh_jti` to correlate sessions with refresh tokens. | `apps/authentication/models.py`, `apps/authentication/services.py` |
| **Lazy authentication** | DRF runs `DEFAULT_AUTHENTICATION_CLASSES` inside `APIView.dispatch()`, *after* Django's `MIDDLEWARE` request phase has already run. | `apps/subscriptions/middleware.py` |
| **Partial unique constraint** | PostgreSQL constraint `uniq_active_subscription_per_user` enforcing at most one `Subscription` row with `status="active"` per user while allowing unlimited historical canceled/expired rows. | `apps/subscriptions/models.py` |
| **PlanSlug** | `TextChoices` enum with canonical slugs: `free`, `pro`, `enterprise`. | `apps/subscriptions/models.py` |
| **Prefix (API key)** | First 12 characters of a generated key (`sk_live_...`), indexed for fast candidate lookup before SHA-256 hash comparison. | `apps/api_keys/models.py` |
| **Request ID** | Per-request UUID4 hex (or incoming `X-Request-ID` header) stored in a `contextvars.ContextVar` so `RequestIDLogFilter` injects `req=<id>` into every log record. | `apps/common/middleware.py` |
| **RequestLog** | Append-only audit table logging authenticated `/api/v1/` requests with method, path, status, duration, IP, user agent, user, and optional `api_key`. | `apps/analytics/models.py` |
| **Role (RBAC)** | `UserRole` enum on `User`: `admin`, `staff`, `customer`. Enforced by `IsAdmin` and `IsStaffOrAbove`. | `apps/users/models.py`, `apps/common/permissions.py` |
| **Selector** | Module containing read-only ORM queries (`selectors.py`), separated from write/transaction business logic (`services.py`). | `apps/users/`, `apps/subscriptions/`, `apps/analytics/` |
| **Success envelope** | Standard JSON shape `{"success": true, "message"?: ..., "data"?: ...}` produced by `success()`. | `apps/common/responses.py` |
| **Unlimited sentinel** | Value `0` on `Plan.request_quota`, `rate_limit_per_minute`, or `duration_days` means unlimited/perpetual; `UsageQuota.quota_remaining` returns `-1` for unlimited quota. | `apps/subscriptions/models.py` |
| **_scope()** | Helper in `apps/analytics/selectors.py` that filters by `user` unless `user is None` (staff system-wide queries). Avoids Django's `filter(user=None)` meaning `user IS NULL`. | `apps/analytics/selectors.py` |
