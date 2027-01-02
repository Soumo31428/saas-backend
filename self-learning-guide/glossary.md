# Glossary

Plain-English definitions for every term used in this guide, tagged with the lesson where it first appears and a real example from `saas-backend-api`.

| Term | Plain-English meaning | First lesson | Repository example |
|---|---|---|---|
| Abstract base model | A Django model class (`abstract = True`) that shares columns with child models without creating its own database table. | 3.1 | `UUIDModel`, `TimeStampedModel`, `BaseModel` in `apps/common/models.py` |
| API key | A long random secret string (`sk_live_...`) used by scripts/servers instead of a username and password. | 1.3 | `APIKey` in `apps/api_keys/models.py` |
| Argon2 | A deliberately slow, memory-heavy password-hashing algorithm designed to frustrate brute-force guessing. | 1.3 | `PASSWORD_HASHERS` in `config/settings/base.py` |
| ASGI | Asynchronous Server Gateway Interface — Python standard for async web servers (present here, unused by Gunicorn prod script). | 2.1 | `config/asgi.py` |
| Atomic transaction | A database block (`@transaction.atomic`) where every write succeeds together or rolls back completely on error. | 1.3 | `create_user`, `subscribe`, `rotate_api_key` |
| Bounded context | An app folder grouped by business responsibility (`users`, `subscriptions`, `api_keys`) rather than technical file type. | 0.2 | `LOCAL_APPS` in `config/settings/base.py` |
| Broker (Celery) | A message queue storing background job tickets until a worker process picks them up. | 1.3 | `CELERY_BROKER_URL` (Redis DB 1) |
| Celery Beat | A scheduler process that puts periodic tasks onto the broker on a timetable. | 1.3 | `beat` service in `docker-compose.yml` |
| Celery worker | A separate background Python process that executes `@shared_task` functions pulled from Redis. | 1.3 | `worker` service in `docker-compose.yml` |
| CI (Continuous Integration) | Automated checks (lint, migrations, tests, secret scan, Docker build) run on every Git push or pull request. | 7.3 | `.github/workflows/ci.yml` |
| Constant-time comparison | Comparing two strings in a fixed amount of time (`hmac.compare_digest`) so timing differences cannot leak secrets. | 1.3 | `constant_time_compare()` in `apps/common/utils.py` |
| `contextvars.ContextVar` | A Python variable isolated per thread/async task so concurrent requests never overwrite each other's state. | 3.3 | `_request_id_ctx` in `apps/common/middleware.py` |
| CORS | Cross-Origin Resource Sharing — HTTP headers controlling which browser websites are allowed to call this API. | 2.1 | `CORS_ALLOWED_ORIGINS` in `config/settings/base.py` |
| Daily rollup | A pre-computed summary row per `(user, date)` so long-range charts don't scan millions of raw logs. | 6.1 | `DailyUsage` in `apps/analytics/models.py` |
| Django REST Framework (DRF) | A toolkit layered on Django adding JSON serializers, `APIView`, authentication, permissions, pagination, and throttling. | 1.2 | `REST_FRAMEWORK` in `config/settings/base.py` |
| `F()` expression | A Django ORM helper pushing math (`requests_used = requests_used + 1`) directly into SQL to prevent lost concurrent updates. | 5.2 | `record_request()` in `apps/subscriptions/services.py` |
| Fixture (pytest) | A reusable setup helper (like a logged-in client or seeded database) injected into test functions by parameter name. | 7.3 | `_seed_plans`, `api_client`, `user`, `auth_client` in `tests/conftest.py` |
| gitleaks | A scanner that checks Git commits for accidentally committed secrets or tokens matching known patterns. | 7.2 | `.gitleaks.toml` and `secrets` job in `.github/workflows/ci.yml` |
| Gunicorn | A production-grade WSGI server that runs multiple Django worker processes/threads concurrently. | 7.2 | `scripts/start-prod.sh` |
| Hash function | A one-way mathematical function turning input text into a fixed-length fingerprint that cannot be reversed. | 1.3 | `hash_token()` (SHA-256) in `apps/common/utils.py` |
| HSTS | HTTP Strict Transport Security — response header instructing browsers to only connect via HTTPS. | 7.2 | `SECURE_HSTS_SECONDS` in `config/settings/production.py` |
| HTTP envelope | A consistent outer JSON wrapper (`{"success": true, "data": ...}` or `{"error": {"code", "message", "details"}}`). | 1.1 | `apps/common/responses.py`, `apps/common/exception_handler.py` |
| Idempotent | Safe to run multiple times without creating duplicates or changing the final result after the first run. | 5.1 | `seed_plans` and `rollup_daily_usage()` |
| `jti` (JWT ID) | A unique identifier claim embedded inside a JWT token, used here to link a refresh token to a `UserSession`. | 4.3 | `UserSession.refresh_jti` in `apps/authentication/models.py` |
| JSON | JavaScript Object Notation — lightweight text format matching Python dicts, lists, strings, numbers, bools, and `None`/`null`. | 1.1 | Request/response bodies across `/api/v1/` |
| JWT | JSON Web Token — a signed (`header.payload.signature`) token carrying readable, tamper-evident claims. | 1.3 | `CustomTokenObtainPairSerializer` in `apps/authentication/tokens.py` |
| Lazy authentication | DRF's pattern of decoding JWT/API-key headers inside `APIView.dispatch()`, *after* Django middleware has already run. | 1.2 | Affects `SubscriptionContextMiddleware` in `apps/subscriptions/middleware.py` |
| MailHog | A local development fake SMTP server with a web inbox UI (`:8025`) so emails never leave your machine. | 2.3 | `mailhog` service in `docker-compose.yml` |
| Mass-assignment attack | Sending unexpected extra fields (like `role: "admin"`) in an update payload hoping the server saves them blindly. | 4.2 | Blocked by `allowed` whitelist in `apps/users/services.py` |
| Middleware | Wrapper classes around Django views; entry code runs top-to-bottom, return code runs bottom-to-top. | 1.2 | `MIDDLEWARE` in `config/settings/base.py` |
| Migration | Versioned Python files telling Django how to create or alter PostgreSQL tables to match `models.py`. | 1.2 | `apps/*/migrations/0001_initial.py`, `0002_initial.py` |
| Multipart email | An email containing both a plaintext `.txt` body and a styled `.html` alternative. | 7.1 | `_send_html_email()` in `apps/authentication/tasks.py` |
| Nginx | A reverse proxy receiving public HTTP traffic, forwarding headers, and proxying API requests to Gunicorn. | 7.2 | `nginx/nginx.conf` |
| OpenAPI 3 | A standard machine-readable specification describing every API endpoint, parameter, auth scheme, and response shape. | 2.2 | `/api/schema/`, `/api/docs/`, `/api/redoc/` via `drf-spectacular` |
| ORM | Object-Relational Mapper — lets Python code query database tables as classes/objects instead of hand-writing SQL. | 1.2 | `User.objects.filter(...)` |
| Pagination | Splitting long lists into fixed-size pages (`page`, `page_size`) with a hard cap (`max_page_size = 100`). | 3.2 | `DefaultPagination` in `apps/common/pagination.py` |
| Partial unique constraint | A PostgreSQL `UNIQUE` index restricted by a `WHERE` condition (`status = 'active'`). | 5.1 | `uniq_active_subscription_per_user` in `apps/subscriptions/models.py` |
| Prefix (API key) | The first 12 characters of an API key (`sk_live_xxxx`), stored unhashed and indexed for fast lookup and display. | 5.3 | `PREFIX_LEN_FOR_DISPLAY = 12` in `apps/api_keys/models.py` |
| RBAC | Role-Based Access Control — granting permissions based on `user.role` (`admin`, `staff`, `customer`). | 3.3 | `IsAdmin`, `IsStaffOrAbove` in `apps/common/permissions.py` |
| Refresh token rotation | Issuing a new refresh token every time `/auth/token/refresh/` is called and blacklisting the old one. | 1.3 | `ROTATE_REFRESH_TOKENS = True` in `config/settings/base.py` |
| Row-level lock | `select_for_update()` — holds a PostgreSQL lock on selected rows until the transaction ends to stop concurrent double-updates. | 5.4 | `rotate_api_key()` in `apps/api_keys/services.py` |
| Selector | A read-side function holding reusable ORM queries and aggregations, keeping complex reads out of views. | 1.2 | `apps/analytics/selectors.py`, `apps/subscriptions/selectors.py` |
| Sentinel value | A special value outside the normal range used to signal a special state (`-1` means "unlimited quota"). | 5.1 | `UsageQuota.quota_remaining` in `apps/subscriptions/models.py` |
| Serializer | A DRF class that validates incoming JSON and converts Python model instances into JSON-safe dictionaries. | 1.2 | `UserSerializer`, `RegistrationSerializer`, `APIKeySerializer` |
| Service layer | Functions holding business rules, state transitions, and DB transactions, independent of HTTP requests. | 1.2 | `apps/*/services.py` |
| SHA-256 | A fast, one-way cryptographic hash producing a 64-character hex digest; safe here for 256-bit random tokens and API keys. | 1.3 | `hash_token()` in `apps/common/utils.py` |
| Stateless | Each HTTP request carries all auth info needed to process it; the server doesn't rely on remembering prior requests in RAM. | 1.1 | JWT Bearer and `X-API-Key` auth headers |
| Throttling | Rate-limiting how many requests a client or user can send per time window (stored in Redis). | 3.3 | `PlanScopedUserThrottle` in `apps/common/throttling.py` |
| TTL (Time To Live) | How long a token remains valid before expiring (`24h` for email verification, `1h` for password reset). | 4.3 | `EMAIL_VERIFICATION_TOKEN_TTL_HOURS` in `config/settings/base.py` |
| User enumeration | A privacy/security leak where different responses reveal whether an email address is registered. | 4.4 | Prevented by silent 200s in `resend_verification()` and `request_password_reset()` |
| UUIDv4 | A random 128-bit identifier (`550e8400-...`) used as primary keys instead of guessable integers (`1, 2, 3`). | 1.3 | `UUIDModel.id` in `apps/common/models.py` |
| WhiteNoise | Middleware allowing Gunicorn to serve compressed static files directly in Python. | 7.2 | `config/settings/production.py` |
| WSGI | Web Server Gateway Interface — standard interface between Gunicorn and synchronous Django apps. | 2.1 | `config/wsgi.py` |
