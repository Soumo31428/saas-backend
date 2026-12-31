# Execution Flows

Verified end-to-end paths through `saas-backend-api`. Every step cites the exact file and symbol that executes.

## Flow 1 — User registration and email verification

1. **Route:** `POST /api/v1/auth/register/` → `config/urls.py` (`api_v1_patterns`) → `apps/authentication/urls.py` → `RegisterView.post` ([views.py](../apps/authentication/views.py)).
   - `permission_classes = [AllowAny]` and `authentication_classes = []` bypass DRF auth.
2. **Validation:** `RegistrationSerializer` ([serializers.py](../apps/authentication/serializers.py)) strips/lowercases `email` and runs `validate_strong_password` ([validators.py](../apps/common/validators.py)).
3. **Atomic registration:** `register_user()` ([services.py](../apps/authentication/services.py), `@transaction.atomic`):
   - Calls `apps.users.services.create_user()` ([services.py](../apps/users/services.py)), which checks `get_user_by_email()` (raises `Conflict(code="email_taken")` on duplicate), calls `User.objects.create_user()`, and lazily calls `enroll_in_free_plan(user)` ([services.py](../apps/subscriptions/services.py)).
   - `enroll_in_free_plan()` looks up `PlanSlug.FREE` via `get_plan_by_slug()` and creates an active perpetual `Subscription` (`expires_at=None`) plus an opening `UsageQuota` spanning 50 years.
   - Calls `issue_verification_token(user)`, which creates a SHA-256 hashed `EmailVerificationToken` (`hash_token()` from `apps/common/utils.py`, TTL `EMAIL_VERIFICATION_TOKEN_TTL_HOURS = 24`) and enqueues `send_verification_email.delay(...)`.
4. **Async email:** Celery worker executes `send_verification_email` ([tasks.py](../apps/authentication/tasks.py)), builds `verify_url` from `settings.FRONTEND_URL`, renders `templates/emails/verification.txt` and `.html`, and sends via `EmailMultiAlternatives` (up to 5 retries with backoff).
5. **Verification:** `POST /api/v1/auth/verify-email/` → `VerifyEmailView.post` → `services.verify_email(token)`:
   - Hashes input token with `hash_token(token)`, checks `token_obj.is_valid()` (raises `ValidationError(code="invalid_token")` if missing/expired/used).
   - Inside `transaction.atomic()`, calls `token_obj.consume()` (sets `used_at`) and sets `user.is_verified = True`.

## Flow 2 — Login, JWT enrichment, refresh, and logout

1. **Login route:** `POST /api/v1/auth/login/` → `LoginView.post` ([views.py](../apps/authentication/views.py)). Keeps default `authentication_classes` so DRF returns HTTP `401` with `WWW-Authenticate` on `AuthenticationFailed`.
2. **Credential & claim check:** `CustomTokenObtainPairSerializer` ([tokens.py](../apps/authentication/tokens.py)):
   - `get_token(user)` embeds `email`, `role`, `is_verified`, and active subscription `plan` slug (fallback `"free"`).
   - `validate()` rejects inactive (`account_disabled`) and unverified (`email_not_verified`) users, and appends `data["user"]` using `UserSerializer`.
3. **Session record:** `LoginView.post` parses the refresh token's `jti`, calls `services.record_session()` to insert a `UserSession` row (`user_agent[:512]`, `client_ip(request)`), and calls `user.mark_logged_in()`.
4. **Refresh:** `POST /api/v1/auth/token/refresh/` → `RefreshView` (subclass of SimpleJWT `TokenRefreshView`). With `ROTATE_REFRESH_TOKENS=True` and `BLACKLIST_AFTER_ROTATION=True` in `config/settings/base.py`, each refresh rotates and blacklists the old refresh token.
5. **Logout:** `POST /api/v1/auth/logout/` → `LogoutView.post` (requires `IsAuthenticated`) → `services.logout(refresh_token_str)` blacklists the refresh token via `token.blacklist()` and calls `session.revoke()` on the matching active `UserSession`.

## Flow 3 — Protected request via API key

1. **Middleware entry:** `RequestIDMiddleware` sets `request.request_id` + contextvar + `X-Request-ID` header; `RequestLoggingMiddleware` starts `time.monotonic()`; `SubscriptionContextMiddleware` sets `request.subscription = None` and `request.subscription_plan_slug = "free"` (since DRF auth has not run yet).
2. **DRF authentication:** View invokes `DEFAULT_AUTHENTICATION_CLASSES`:
   - `JWTAuthentication` returns `None` (no `Bearer` header).
   - `APIKeyAuthentication.authenticate()` ([authentication.py](../apps/api_keys/authentication.py)) extracts `X-API-Key` (or `Authorization: Api-Key ...`), computes `prefix = plaintext[:12]` and `provided_hash = sha256(plaintext)`.
   - Queries active candidates (`prefix=prefix, revoked_at__isnull=True`) with `select_related("user")`, compares hashes via `constant_time_compare()`, rejects disabled users, calls `candidate.mark_used()` to update `last_used_at`, and returns `(candidate.user, candidate)`.
3. **Throttling & permissions:** `PlanScopedUserThrottle` reads `request.subscription_plan_slug` (defaults to `"free"` when middleware saw `AnonymousUser`). Permission classes verify access.
4. **Response envelope:** Successful views call `success()` ([responses.py](../apps/common/responses.py)). Errors flow through `custom_exception_handler()` ([exception_handler.py](../apps/common/exception_handler.py)) into `{"error": {"code", "message", "details"}}`.
5. **Middleware exit:** `RequestAnalyticsMiddleware` checks `request.path.startswith("/api/v1/")` and `request.user.is_authenticated`, creates a `RequestLog` row (attaching `api_key` if `isinstance(request.auth, APIKey)`), and calls `record_request(user)` (exceptions swallowed). `RequestLoggingMiddleware` logs status and duration, and `RequestIDMiddleware` attaches `X-Request-ID` and resets the contextvar.

> Note: Check [open-questions.md](open-questions.md) regarding how `request.user` propagates back to Django's `HttpRequest` after DRF auth finishes.

## Flow 4 — Plan upgrade and nightly expiry sweep

1. **Upgrade:** `POST /api/v1/subscriptions/subscribe/` → `SubscribeView.post` → `services.subscribe(user=request.user, plan_slug=...)` ([services.py](../apps/subscriptions/services.py), `@transaction.atomic`):
   - Fetches active plan via `get_plan_by_slug()` (`NotFound` if missing).
   - Checks active subscription (`Conflict` if already on that plan).
   - Cancels existing active subscription *before* inserting the new one so PostgreSQL's partial unique constraint `uniq_active_subscription_per_user` is satisfied.
   - Calls `_create_subscription()` to insert the new `Subscription` and its opening `UsageQuota`.
2. **Nightly expiry:** Celery beat triggers `subscriptions.expire_due_subscriptions` (`expire_due_subscriptions_task` in [tasks.py](../apps/subscriptions/tasks.py)) → `services.expire_due_subscriptions()`.
   - Finds active rows with `expires_at <= now`.
   - Per row, inside `transaction.atomic()`, marks `status = EXPIRED` and calls `enroll_in_free_plan(sub.user)`.

## Flow 5 — Analytics rollup and dashboard reads

1. **Nightly rollup:** Celery beat triggers `analytics.rollup_daily_usage` (`rollup_daily_usage_task` in [tasks.py](../apps/analytics/tasks.py)) → `rollup_daily_usage(target_date)` ([selectors.py](../apps/analytics/selectors.py)).
   - Defaults to yesterday (`timezone.now().date() - timedelta(days=1)`).
   - Groups `RequestLog` rows by `user_id` with `Count`, filtered error `Count(status_code__gte=400)`, and `Avg(response_ms)`.
   - Idempotently writes `DailyUsage` via `update_or_create(user_id=..., date=target_date, ...)`.
2. **Customer dashboard:** `GET /api/v1/dashboard/overview/` → `OverviewView.get` ([views.py](../apps/dashboard/views.py)) composes `UserSerializer`, `SubscriptionSerializer`, `usage_summary(user, days=30)` (reads `RequestLog`), and active `APIKey` count.
3. **Monthly chart:** `GET /api/v1/dashboard/usage/monthly/?months=6` → `monthly_chart(user, months=6)` reads `DailyUsage`.
4. **Staff dashboard:** `GET /api/v1/dashboard/system/overview/` (and `/system/usage/daily/`, `/system/usage/monthly/`) require `IsStaffOrAbove` and pass `user=None` into the same selectors; `_scope()` explicitly leaves the queryset unfiltered when `user is None`.

## Flow 6 — Container startup and CI verification

- **Dev startup:** `docker-compose.yml` waits for `postgres` and `redis` healthchecks, runs `scripts/entrypoint.sh` (`pg_isready` loop → `migrate --noinput` → `seed_plans` when `RUN_MIGRATIONS=true`), then `exec`s `runserver 0.0.0.0:8001`.
- **Prod startup:** `docker-compose.prod.yml` adds `COLLECT_STATIC=true` and runs `scripts/start-prod.sh` (Gunicorn `gthread` on `0.0.0.0:8001`) behind `nginx/nginx.conf`.
- **CI (`.github/workflows/ci.yml`):** 5 parallel jobs on push to `main` / PR / manual dispatch: `lint` (`ruff check` + `manage.py check`), `migrations` (`makemigrations --check --dry-run`), `test` (PostgreSQL 16 service + `migrate` + `pytest -q`), `secrets` (`gitleaks` v8.24.3 with `.gitleaks.toml`), and `docker` (`docker compose config --quiet` + `docker compose build web`).
