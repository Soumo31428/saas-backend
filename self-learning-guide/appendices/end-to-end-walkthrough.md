# Appendix B · End-to-End Request Walkthrough

Two complete real flows traced step by step from the HTTP request to the final JSON response and database writes—including error paths. *(All steps traced statically from inspected source files; live runtime was not executed locally.)*

---

## Trace 1: API-key request (`GET /api/v1/users/me/`)

Caller sends:

```http
GET /api/v1/users/me/ HTTP/1.1
Host: localhost:8001
X-API-Key: sk_live_<your_key>
```

### Way IN (outermost -> innermost)

1. **Reverse proxy & server (prod):** `nginx/nginx.conf` forwards `Host`, `X-Real-IP`, `X-Forwarded-For`, `X-Forwarded-Proto` to `web:8001` (`scripts/start-prod.sh` Gunicorn running `config.wsgi:application`).
2. **Django built-in middleware** (`config/settings/base.py:85-92`): security headers, CORS check, session cookie (none), CSRF, `AuthenticationMiddleware` sets `request.user = AnonymousUser` (no session cookie!).
3. **`RequestIDMiddleware`** (`apps/common/middleware.py:42-51`): generates a 32-char UUID hex `request_id` (or reuses incoming `X-Request-ID`), sets `request.request_id`, and stores it in `_request_id_ctx` via `contextvars`.
4. **`RequestLoggingMiddleware`** (`apps/common/middleware.py:60-62`): records `start = time.monotonic()` and calls next middleware.
5. **`RequestAnalyticsMiddleware`** (`apps/analytics/middleware.py:25-26`): calls next middleware right away (does all its work on the way OUT).
6. **`SubscriptionContextMiddleware`** (`apps/subscriptions/middleware.py:20-33`): sees `AnonymousUser`, so sets `request.subscription = None` and `request.subscription_plan_slug = "free"`.
7. **URL routing:** `config/urls.py:36` strips `/api/v1/`, matches `"users/"` -> `apps/users/urls.py:11` matches `"me/"` -> `MeView.as_view()`.
8. **DRF `APIView.dispatch()` — Authentication** (`config/settings/base.py:191-194`):
   - Tries `JWTAuthentication` first: no `Authorization: Bearer ...` header -> returns `None`.
   - Tries `APIKeyAuthentication.authenticate()` (`apps/api_keys/authentication.py:27-51`):
     - `_extract_key()` reads `request.META["HTTP_X_API_KEY"]`.
     - `split_prefix()` slices first 12 chars; `compute_hash()` computes SHA-256 hex digest.
     - Queries `APIKey.objects.select_related("user").filter(prefix=prefix, revoked_at__isnull=True)`.
     - Calls `constant_time_compare(candidate.key_hash, provided_hash)`.
     - Checks `candidate.user.is_active` (if `False`, raises `401`).
     - Calls `candidate.mark_used()` updating `last_used_at` in PostgreSQL.
     - Returns `(candidate.user, candidate)` -> sets `drf_request.user` and `drf_request.auth`.
9. **DRF Permissions:** `MeView.permission_classes = [IsAuthenticated]` -> passes!
10. **DRF Throttling:** `PlanScopedUserThrottle.get_cache_key()` (`apps/common/throttling.py:24-33`) reads `request.subscription_plan_slug` (still `"free"` from step 6!), increments Redis counter `saas:1:throttle_plan_free_<user_uuid>` against `60/min`. *(If over limit, raises `Throttled` -> HTTP `429` JSON envelope!)*
11. **View execution:** `MeView.get()` (`apps/users/views.py:29-30`) serializes `request.user` via `UserSerializer` (omitting `password`) and returns `success(...)` -> HTTP `200` `{"success": true, "data": {...}}`.

### Way OUT (innermost -> outermost)

12. **`SubscriptionContextMiddleware`**: returns response immediately.
13. **`RequestAnalyticsMiddleware`** (`apps/analytics/middleware.py:28-73`):
    - Path starts with `/api/v1/` and `request.user.is_authenticated` is `True`.
    - Creates `RequestLog` row:
      - `api_key`: checks `getattr(request, "auth", None)` (**Unverified** at runtime whether DRF sets it on Django's `HttpRequest`!).
      - `response_ms`: reads `getattr(request, "_duration_ms", 0)` -> **`0`**, because step 14 hasn't run yet!
      - `ip_address`: calls `client_ip(request)`.
    - Calls `apps.subscriptions.services.record_request(user)`: increments `UsageQuota.requests_used` atomically with `F("requests_used") + 1` (swallows any `QuotaExceeded` exception so the already-built `200` response still returns).
14. **`RequestLoggingMiddleware`** (`apps/common/middleware.py:63-75`): calculates `duration_ms`, emits structured log line carrying `req=<request_id>`, and sets `request._duration_ms = duration_ms` (too late for step 13).
15. **`RequestIDMiddleware`** (`apps/common/middleware.py:49-51`): resets `_request_id_ctx` in `finally:` and attaches response header `X-Request-ID: <request_id>`.

### Error path (invalid or revoked API key)

- At step 8, no candidate matches `constant_time_compare`, so `APIKeyAuthentication` raises `exceptions.AuthenticationFailed("Invalid API key.")`.
- `authenticate_header()` returns `"Api-Key"`, so DRF keeps status `401 Unauthorized` with `WWW-Authenticate: Api-Key`.
- `custom_exception_handler()` (`apps/common/exception_handler.py:44-102`) wraps it into:
  ```json
  {
    "error": {
      "code": "authentication_failed",
      "message": "Invalid API key.",
      "details": {}
    }
  }
  ```
- Steps 12–15 still run on the way out (step 13 skips logging because `request.user` is not authenticated!).

---

## Trace 2: Signup to first login (`POST /auth/register/` -> `verify-email` -> `login`)

1. `POST /api/v1/auth/register/` -> `RegisterView.post()` -> `RegistrationSerializer` (lowercases email, runs `validate_strong_password`).
2. `authentication.services.register_user()` opens `@transaction.atomic`:
   - Calls `users.services.create_user()` -> checks `get_user_by_email` (duplicate -> `409 Conflict`, `code="email_taken"`) -> `User.objects.create_user()` (Argon2 hash, `is_verified=False`) -> `subscriptions.services.enroll_in_free_plan(user)` (creates `Subscription` + 50-year `UsageQuota`).
   - Calls `issue_verification_token(user)` -> generates 32-byte URL-safe token -> stores SHA-256 `token_hash` (24h TTL) -> enqueues `send_verification_email.delay(user_id=str(user.id), token=plaintext)` onto Redis DB 1 *(note: dispatched inside transaction before commit!)*.
3. Celery `worker` renders `templates/emails/verification.{txt,html}` and sends via SMTP (MailHog in dev; retries up to 5× on failure).
4. User copies token from email -> `POST /api/v1/auth/verify-email/` -> `verify_email()` hashes input, checks `is_valid()` (`used_at is None` and not expired), atomically calls `consume()` and sets `user.is_verified = True`.
5. `POST /api/v1/auth/login/` -> `LoginView.post()` -> `CustomTokenObtainPairSerializer`:
   - Checks password + `is_active` + `is_verified` (`401 email_not_verified` if unverified).
   - Embeds `email`, `role`, `is_verified`, `plan` into JWT.
   - Calls `services.record_session()` (stores refresh `jti`, `user_agent[:512]`, `client_ip`).
   - Calls `user.mark_logged_in()` (updates `last_login_at`).
   - Returns `200` `{"success": true, "message": "Login successful.", "data": {"refresh": "...", "access": "...", "user": {...}}}`.
