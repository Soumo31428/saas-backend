# Glossary

Alphabetical plain-English definitions for technical terms used in this guide. Only terms that appear in this repository's lessons are listed here.

| Term | Plain-English meaning | First lesson | Repository example |
| --- | --- | --- | --- |
| Abstract model | A Django model base class that adds reusable fields without creating its own database table. | 3.1 | `UUIDModel`, `TimeStampedModel`, `BaseModel` in `apps/common/models.py` |
| API (Application Programming Interface) | A structured menu of URLs and rules that lets one program ask another program for data or actions. | 1.1 | Endpoints under `/api/v1/` in `config/urls.py` |
| API key | A long random secret string passed in a request header so scripts or services can prove who they are without logging in interactively. | 1.3 | `sk_live_...` keys in `apps/api_keys/models.py` |
| Argon2 | A slow, memory-hard password-hashing algorithm designed to make guessing leaked passwords expensive. | 1.3 | `PASSWORD_HASHERS` in `config/settings/base.py` |
| ASGI | Asynchronous Server Gateway Interface; the modern Python standard connecting async web servers to Django. | 2.1 | `config/asgi.py` |
| Atomic operation | An update performed as one indivisible database step so two requests running at the same time cannot overwrite each other's count. | 5.2 | `F("requests_used") + 1` in `apps/subscriptions/services.py` |
| Authentication | Checking *who* is making a request (for example, verifying a JWT token or API key). | 1.1 | `JWTAuthentication` and `APIKeyAuthentication` |
| Authorization (permissions) | Checking *what* an authenticated user is allowed to do (for example, whether they have the `staff` or `admin` role). | 1.1 | `IsStaffOrAbove` in `apps/common/permissions.py` |
| Blacklist (token) | A database list of revoked refresh tokens so they can no longer be exchanged for new access tokens. | 1.3 | `rest_framework_simplejwt.token_blacklist` in `config/settings/base.py` |
| Bounded context (Django app) | A self-contained module dedicated to one business area (like `users` or `subscriptions`) instead of grouping all files by technical type. | 1.2 | `LOCAL_APPS` in `config/settings/base.py` |
| Celery | A Python background job system that runs slow or scheduled tasks (like sending emails or nightly rollups) outside the HTTP request cycle. | 1.3 | `config/celery.py` |
| Celery Beat | Celery's alarm-clock process that triggers periodic tasks on a schedule. | 1.3 | `beat` service in `docker-compose.yml` |
| CI (Continuous Integration) | Automated checks run on every push or pull request to catch lint issues, missing migrations, broken tests, or leaked secrets. | 7.3 | `.github/workflows/ci.yml` |
| Constant-time comparison | Comparing two secret hashes so the check takes the same time regardless of where the first wrong character is, preventing timing leaks. | 3.1 | `constant_time_compare` in `apps/common/utils.py` |
| `contextvars` | Python standard-library storage that keeps a variable separate for each active request/thread/task without passing it as a function argument. | 3.3 | `_request_id_ctx` in `apps/common/middleware.py` |
| CORS | Cross-Origin Resource Sharing; browser security rules controlling which frontend websites may call this API. | 2.1 | `CORS_ALLOWED_ORIGINS` in `config/settings/base.py` |
| Database transaction | A group of database writes that either all succeed together (commit) or all undo together (rollback) if an error occurs. | 4.2 | `@transaction.atomic` in `apps/users/services.py` |
| DRF (Django REST Framework) | A library built on Django for writing JSON APIs, handling serializers, auth, permissions, throttling, pagination, and error responses. | 1.2 | `REST_FRAMEWORK` dict in `config/settings/base.py` |
| Endpoint | A specific combination of HTTP method and URL path that triggers one API action. | 1.1 | `POST /api/v1/auth/login/` |
| Envelope (JSON) | A consistent wrapper object around API responses so clients always know where to find success data or error details. | 1.1 | `success()` in `apps/common/responses.py` and `custom_exception_handler` |
| Environment variable | A key-value setting passed into a running program from outside its source code (for example, from `.env` or Docker). | 0.2 | `DJANGO_SECRET_KEY`, `POSTGRES_HOST` in `.env.example` |
| Factory (test) | A helper class that builds valid database records for tests with sensible defaults so each test only specifies what it cares about. | 7.3 | `UserFactory` in `tests/factories.py` |
| Feature flag | A boolean toggle stored in data (rather than hardcoded) that controls whether a plan includes a capability. | 5.1 | `Plan.features` JSON in `apps/subscriptions/models.py` |
| Fixture (pytest) | A reusable setup function that provides test objects (like an authenticated API client or seeded plans) to test functions. | 7.3 | `auth_client` in `tests/conftest.py` |
| Foreign key | A database column storing the ID of a row in another table, linking records together (for example, a subscription belonging to a user). | 1.2 | `Subscription.user` in `apps/subscriptions/models.py` |
| Gunicorn | A production-ready Python WSGI server that runs multiple worker processes/threads to serve Django requests concurrently. | 7.2 | `scripts/start-prod.sh` |
| Hash (SHA-256) | A one-way mathematical fingerprint of text. You can recompute the hash to verify a match, but you cannot reverse it back to the original secret. | 1.3 | `hash_token` in `apps/common/utils.py` |
| Health check (liveness probe) | A tiny endpoint returning `200 OK` so orchestrators and load balancers know the server is alive. | 2.2 | `health` view at `/health/` in `config/urls.py` |
| HSTS | HTTP Strict Transport Security; a response header telling browsers to connect only over HTTPS in the future. | 7.2 | `SECURE_HSTS_SECONDS` in `config/settings/production.py` |
| HTTP header | Metadata sent as `Name: Value` lines alongside an HTTP request or response (for auth tokens, content types, request IDs, and so on). | 1.1 | `X-API-Key`, `Authorization`, `X-Request-ID` |
| HTTP method | The verb saying what action a client wants: `GET` (read), `POST` (create/action), `PATCH` (partial update), etc. | 1.1 | `MeView.get` and `MeView.patch` in `apps/users/views.py` |
| HTTP status code | A three-digit number summarizing the outcome of a request (2xx success, 4xx client error, 5xx server error). | 1.1 | `409 Conflict`, `429 Too Many Requests` |
| Idempotent | Safe to run multiple times without creating duplicates or breaking state. | 5.1 | `seed_plans.py` using `update_or_create` |
| Index (database) | A sorted lookup structure on one or more table columns that speeds up searching, at a small extra cost on writes. | 3.1 | `db_index=True` on `User.email` |
| JSON | JavaScript Object Notation; a plain-text data format shaped much like Python dictionaries, lists, strings, numbers, booleans, and `null`. | 1.1 | `{"status": "ok"}` from `/health/` |
| `jti` (JWT ID) | A unique identifier claim embedded inside a JWT so the server can track or revoke that specific token. | 4.3 | `UserSession.refresh_jti` in `apps/authentication/models.py` |
| JWT (JSON Web Token) | A signed, base64-encoded package containing claims (like user ID, role, expiry) that the server can verify without looking up a session table. | 1.3 | `CustomTokenObtainPairSerializer` in `apps/authentication/tokens.py` |
| Lazy import | Putting an `import` statement inside a function instead of the top of the file, often to avoid circular import loops between two apps. | 4.2 | `enroll_in_free_plan` import in `apps/users/services.py` |
| Manager (Django) | The object attached to `Model.objects` that provides database query helpers like `.filter()` and `.create_user()`. | 4.1 | `UserManager` in `apps/users/managers.py` |
| Message broker | A queue service that stores background job messages sent by Django until a Celery worker picks them up. | 1.3 | Redis URL in `CELERY_BROKER_URL` |
| Middleware | Code wrapped around Django views like layers of an onion; every request passes inward through it and every response passes back outward. | 1.2 | `MIDDLEWARE` in `config/settings/base.py` |
| Migration | A versioned Python script generated by Django that applies table/column/index changes to PostgreSQL. | 1.2 | `apps/users/migrations/0001_initial.py` |
| Model (Django) | A Python class describing a database table, its columns, constraints, and row-level helper methods. | 1.2 | `Plan`, `Subscription`, `UsageQuota` in `apps/subscriptions/models.py` |
| Multi-stage Docker build | Building dependencies in a temporary image stage, then copying only the needed runtime files into a smaller final image. | 2.3 | `Dockerfile` (`builder` and `runtime` stages) |
| Nginx | A fast web server and reverse proxy that sits in front of Gunicorn in production to forward traffic and set proxy headers. | 7.2 | `nginx/nginx.conf` |
| One-shot token | A secret token (for email verification or password reset) that works once and then records `used_at` so replays fail. | 4.3 | `EmailVerificationToken.consume()` |
| OpenAPI / Swagger / Redoc | A machine-readable description of every API endpoint (`OpenAPI 3`), rendered into interactive docs (`Swagger UI`) and readable docs (`Redoc`). | 1.1 | `/api/schema/`, `/api/docs/`, `/api/redoc/` |
| ORM (Object-Relational Mapper) | A tool (Django's ORM) that translates Python method calls like `.filter(...)` into SQL queries for PostgreSQL. | 1.2 | `get_active_subscription` in `apps/subscriptions/selectors.py` |
| Pagination | Splitting long list responses into smaller numbered pages (`page`, `page_size`). | 3.2 | `DefaultPagination` in `apps/common/pagination.py` |
| Partial unique constraint | A database uniqueness rule that applies only to rows matching a condition (for example, only `status='active'`). | 5.1 | `uniq_active_subscription_per_user` in `apps/subscriptions/models.py` |
| RBAC | Role-Based Access Control; deciding permissions from a user's assigned role (`customer`, `staff`, `admin`). | 3.3 | `UserRole` and `apps/common/permissions.py` |
| Redis | An in-memory key-value store used here for caching/throttling counters and as Celery's message broker. | 1.3 | `REDIS_URL` in `config/settings/base.py` |
| Refresh-token rotation | Issuing a brand-new refresh token every time the client refreshes, while blacklisting the old refresh token. | 1.3 | `ROTATE_REFRESH_TOKENS` in `config/settings/base.py` |
| Reverse proxy | A server facing clients that forwards requests to an internal app server behind it, adding headers like `X-Forwarded-Proto`. | 7.2 | `nginx/nginx.conf` |
| Rollup | A pre-computed summary table (here, one row per user per day) built from raw append-only event rows. | 6.1 | `DailyUsage` in `apps/analytics/models.py` |
| Selector | In this repo's layered pattern, a function dedicated strictly to *reading* data from the ORM. | 1.2 | `apps/analytics/selectors.py` |
| Sentry | An external error-monitoring service that captures unhandled production exceptions (configured only when `SENTRY_DSN` is set). | 7.2 | `config/settings/production.py` |
| Serializer (DRF) | A class that validates incoming JSON into Python data and converts model instances back into JSON-safe dictionaries. | 1.2 | `RegistrationSerializer` in `apps/authentication/serializers.py` |
| Service layer | Functions holding business rules and database transactions, kept separate from HTTP views so views, CLI commands, and Celery tasks can reuse them. | 1.2 | `apps/subscriptions/services.py` |
| Signal (Django) | A hook that fires automatically when certain model events happen (reserved as an empty placeholder in this repo). | 4.1 | `apps/users/signals.py` |
| SMTP | Simple Mail Transfer Protocol; the standard protocol for sending emails (captured locally by MailHog during development). | 2.3 | `EMAIL_HOST` in `config/settings/base.py` |
| Throttling (rate limiting) | Capping how many requests a client can make per time window (for example, `60/min`) to protect the API from abuse or overload. | 3.3 | `PlanScopedUserThrottle` in `apps/common/throttling.py` |
| TTL (Time To Live) | How long a token or cached value stays valid before expiring. | 2.1 | `EMAIL_VERIFICATION_TOKEN_TTL_HOURS = 24` |
| UUID | Universally Unique Identifier; a 128-bit random ID (like `550e8400-e29b-...`) used instead of predictable sequential integers `1, 2, 3`. | 3.1 | `UUIDModel` in `apps/common/models.py` |
| Virtual environment (`venv`) | An isolated folder holding a project's own Python interpreter and installed packages so projects do not clash. | 0.2 | `.venv` in `README.md`, `/opt/venv` in `Dockerfile` |
| WhiteNoise | Middleware allowing Gunicorn/Django to serve collected static files directly with compression and caching headers. | 7.2 | `config/settings/production.py` |
| WSGI | Web Server Gateway Interface; the standard Python interface connecting synchronous servers like Gunicorn to Django. | 2.1 | `config/wsgi.py` |
