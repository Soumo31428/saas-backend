# Appendix B · End-to-End Walkthroughs

This appendix traces two real HTTP requests from the moment they arrive to the moment the JSON response leaves, naming every file and function along the way. Both traces are **predicted from static source inspection** (the server was not started in this session).

## Trace 1: Registering a new user (`POST /api/v1/auth/register/`)

Input body:

```json
{"email": "Alice@Example.com", "password": "StrongPass!123", "first_name": "Alice"}
```

### Step-by-step happy path

1. **Middleware (inward)** — `config/settings/base.py`:
   - `SecurityMiddleware` through `XFrameOptionsMiddleware` inspect/protect the request.
   - `RequestIDMiddleware` (`apps/common/middleware.py`) reads `HTTP_X_REQUEST_ID` or generates `uuid.uuid4().hex`, stores it on `request.request_id`, and sets `_request_id_ctx`.
   - `RequestLoggingMiddleware` (`apps/common/middleware.py`) records `start = time.monotonic()` and calls down.
   - `RequestAnalyticsMiddleware` (`apps/analytics/middleware.py`) immediately calls down (its logging runs on the way back out).
   - `SubscriptionContextMiddleware` (`apps/subscriptions/middleware.py`) sets `request.subscription = None` and `request.subscription_plan_slug = "free"` (no Django session user).
2. **URL routing** — `config/urls.py`:
   - Matches `path("api/v1/", ...)` → `path("auth/", include("apps.authentication.urls"))` → `path("register/", RegisterView.as_view(), name="register")`.
3. **DRF view setup** — `apps/authentication/views.py` (`RegisterView`):
   - `permission_classes = [AllowAny]` and `authentication_classes = []`, so unauthenticated callers are allowed and no token parsing happens.
   - Throttling runs (in non-test environments): `PlanScopedUserThrottle.get_cache_key` returns `None` for anonymous users, so `AnonRateThrottle` applies (`30/min`).
4. **Validation** — `apps/authentication/serializers.py` (`RegistrationSerializer`):
   - `validate_email` strips whitespace and lowercases `"Alice@Example.com"` → `"alice@example.com"`.
   - `validate_password` calls `validate_strong_password` (`apps/common/validators.py`): length ≥ 10, letter, digit, special char.
5. **Service layer** — `apps/authentication/services.py` (`register_user`):
   - Decorated with `@transaction.atomic`.
   - Calls `apps.users.services.create_user(...)`:
     - Calls `get_user_by_email(email)` (`apps/users/selectors.py`); none exists.
     - Calls `User.objects.create_user(...)` (`apps/users/managers.py`), hashing password with Argon2 (`config/settings/base.py`) and saving to `users_user`.
     - Lazily imports and calls `enroll_in_free_plan(user)` (`apps/subscriptions/services.py`), fetching `Plan(slug="free")` and creating a `Subscription(status="active", expires_at=None)` plus an opening `UsageQuota`.
   - Calls `issue_verification_token(user)`:
     - Generates URL-safe plaintext token via `generate_secure_token()` (`apps/common/utils.py`).
     - Stores `hash_token(plaintext)` (SHA-256) in `auth_email_verification_token` with 24-hour expiry.
     - Calls `send_verification_email.delay(user_id=str(user.id), token=plaintext)` (queued on Redis broker **before** the atomic block finishes committing—a subtle race discussed in [4.4](../04-users-and-auth/04-auth-services-views-and-session-quirks.md)).
   - Transaction commits on return.
6. **Response** — `RegisterView.post`:
   - Serializes the user via `UserSerializer(user).data` (excludes password!).
   - Wraps it via `success(..., "Account created. Check your email to verify.", status=201)` (`apps/common/responses.py`).
7. **Middleware (outward)**:
   - `RequestAnalyticsMiddleware` sees `request.user` is still anonymous and skips `RequestLog`.
   - `RequestLoggingMiddleware` computes `duration_ms`, emits `INFO ... req=<id> :: POST /api/v1/auth/register/ -> 201 in <n>ms`, and stashes `request._duration_ms`.
   - `RequestIDMiddleware` resets `_request_id_ctx` and sets response header `X-Request-ID`.
8. **Async follow-up** — Celery worker picks up `authentication.send_verification_email` (`apps/authentication/tasks.py`), looks up `User` by `user_id`, renders `templates/emails/verification.{txt,html}`, and sends via SMTP (MailHog in dev).

### Error path: duplicate email

- In step 5, `get_user_by_email("alice@example.com")` finds an existing row.
- `create_user` raises `Conflict("An account with this email already exists.", code="email_taken")` (`apps/common/exceptions.py`).
- `@transaction.atomic` rolls back any partial DB work.
- DRF invokes `custom_exception_handler` (`apps/common/exception_handler.py`), returning HTTP `409`:
  ```json
  {
    "error": {
      "code": "email_taken",
      "message": "An account with this email already exists.",
      "details": {}
    }
  }
  ```

---

## Trace 2: Calling the dashboard with an API key (`GET /api/v1/dashboard/overview/`)

Request header: `X-API-Key: sk_live_<your-key>`

### Step-by-step happy path

1. **Middleware (inward)**:
   - `RequestIDMiddleware` assigns `request.request_id` and sets contextvar.
   - `RequestLoggingMiddleware` captures `start = time.monotonic()`.
   - `RequestAnalyticsMiddleware` calls down.
   - `SubscriptionContextMiddleware` runs **before** DRF authenticates the API key, so `request.user` is `AnonymousUser` → `request.subscription` is `None` and `request.subscription_plan_slug` is `"free"`.
2. **URL routing** — `config/urls.py` → `apps/dashboard/urls.py` → `OverviewView.as_view()`.
3. **DRF authentication** — `REST_FRAMEWORK["DEFAULT_AUTHENTICATION_CLASSES"]`:
   - `JWTAuthentication` sees no `Authorization: Bearer ...` header and returns `None`.
   - `APIKeyAuthentication.authenticate` (`apps/api_keys/authentication.py`):
     - Reads `HTTP_X_API_KEY`.
     - Computes `prefix = split_prefix(plaintext)` (first 12 characters) and `provided_hash = compute_hash(plaintext)` (SHA-256).
     - Queries `APIKey.objects.select_related("user").filter(prefix=prefix, revoked_at__isnull=True)`.
     - Loops candidates and compares hashes using `constant_time_compare`.
     - Verifies `candidate.user.is_active`, calls `candidate.mark_used()` to update `last_used_at`, and returns `(candidate.user, candidate)`.
     - DRF attaches `user` and `auth` (the `APIKey` instance) to the request.
4. **Permissions & throttling**:
   - `IsAuthenticated` passes.
   - `PlanScopedUserThrottle` reads `request.subscription_plan_slug`, which is still `"free"` (because middleware ran before DRF auth), so even Pro/Enterprise API-key callers get bucketed under `plan_free` (`60/min`) in the current code!
5. **View & selectors** — `apps/dashboard/views.py` (`OverviewView.get`):
   - Fetches `sub = get_active_subscription(user)` (`apps/subscriptions/selectors.py`).
   - Serializes `user_summary` (`UserSerializer`) and `subscription` (`SubscriptionSerializer`, which calls `get_current_quota`).
   - Calls `usage_summary(user, days=30)` (`apps/analytics/selectors.py`), querying `RequestLog`.
   - Counts active keys: `APIKey.objects.filter(user=user, revoked_at__isnull=True).count()`.
   - Wraps payload in `success(data)` (`200 OK`).
6. **Middleware (outward)**:
   - `RequestAnalyticsMiddleware` sees `/api/v1/` and authenticated `user`:
     - Checks `isinstance(getattr(request, "auth", None), APIKey)`. (Note: `request.auth` is set on DRF's wrapper, whereas middleware receives Django's `HttpRequest`—see [6.1](../06-analytics-and-dashboard/01-request-logging-middleware-and-models.md) for why to check this carefully when running locally.)
     - Reads `getattr(request, "_duration_ms", 0)` → **`0`**, because `RequestLoggingMiddleware` has not resumed yet!
     - Inserts a `RequestLog` row and calls `record_request(user)` (`apps/subscriptions/services.py`) to atomically increment `UsageQuota.requests_used` (swallowing any `QuotaExceeded` error because the response is already built).
   - `RequestLoggingMiddleware` computes the real `duration_ms`, logs the line with `req=<id>`, and sets `request._duration_ms` (too late for analytics!).
   - `RequestIDMiddleware` resets `_request_id_ctx` and adds `X-Request-ID`.

### Error path: invalid or revoked key

- In step 3, no active `APIKey` matches the prefix + hash, so `APIKeyAuthentication` raises DRF's `AuthenticationFailed("Invalid API key.")`.
- `custom_exception_handler` returns HTTP `401` with `WWW-Authenticate: Api-Key` and body:
  ```json
  {
    "error": {
      "code": "authentication_failed",
      "message": "Invalid API key.",
      "details": {}
    }
  }
  ```
- In step 6, `RequestAnalyticsMiddleware` sees an unauthenticated user and does not log the failed attempt to `RequestLog`.

Back to [Guide Home](../README.md).
