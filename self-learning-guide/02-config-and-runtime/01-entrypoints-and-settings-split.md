# 2.1 · Entrypoints and Settings Split

**Time:** 25 minutes · **Before this:** [Part 1 Index](../01-foundations/README.md) · **Part:** [Part 2](README.md)

**You will learn:**
- Every file that can start this application (`manage.py`, `wsgi.py`, `asgi.py`, `celery.py`).
- Why `config/settings/` is split into `base.py`, `development.py`, `production.py`, and `test.py`.
- Which environment variables configure the project (names and purposes only, no secrets).
- Two subtle settings quirks: `CELERY_RESULT_BACKEND` and `MIDDLEWARE.insert()`.

## Read

Think of `config/` as the main power switchboard for the project. Every way you start Django—the CLI (`manage.py`), the production web server (`wsgi.py`), the async entrypoint (`asgi.py`), or Celery (`celery.py`)—runs the **same codebase**, just pointing `DJANGO_SETTINGS_MODULE` at a different settings file.

> **How this repo uses settings**
> - *Usually in small Django tutorials:* One big `settings.py` file with `DEBUG = True` hardcoded.
> - *In this repo:* `config/settings/` splits into `base.py` (shared), `development.py` (debug + toolbar), `production.py` (HTTPS/HSTS/Sentry), and `test.py` (fast MD5 hashing + eager Celery + in-memory email/cache).
> - *Why:* Production stays locked down by default (`DJANGO_DEBUG` defaults to `False`), and tests run without needing a `.env` file.

| Entrypoint | Default settings module | Used by |
|---|---|---|
| `manage.py` | `config.settings.development` | Local CLI commands (`runserver`, `migrate`, `seed_plans`, `createsuperuser`) |
| `config/wsgi.py` | `config.settings.production` | Gunicorn in production (synchronous HTTP) |
| `config/asgi.py` | `config.settings.production` | ASGI servers (async HTTP/WebSockets — present for completeness; not used by `start-prod.sh`) |
| `config/celery.py` | `config.settings.development` | `celery -A config worker` and `celery -A config beat` |
| `pytest.ini` | `config.settings.test` | `pytest` test suite |

Where the analogy stops: Django settings are **plain Python modules** executed at import time. If an environment variable is missing and has no default (like `env("POSTGRES_DB")` in `base.py`), Python crashes immediately on import with `ImproperlyConfigured`—which is intentional ("fail fast").

### Environment variables (from `.env.example`, no secret values)

| Group | Variable names | Purpose |
|---|---|---|
| Django core | `DJANGO_SETTINGS_MODULE`, `DJANGO_SECRET_KEY`, `DJANGO_DEBUG`, `DJANGO_ALLOWED_HOSTS` | Settings file, signing key, debug mode, accepted `Host` headers |
| PostgreSQL | `POSTGRES_DB`, `POSTGRES_USER`, `POSTGRES_PASSWORD`, `POSTGRES_HOST`, `POSTGRES_PORT` | Database connection |
| Redis / Celery | `REDIS_URL`, `CELERY_BROKER_URL`, `CELERY_RESULT_BACKEND` | Cache (`db 0`), Celery broker (`db 1`), and documented result backend (`db 2` — see quirk below!) |
| JWT | `JWT_ACCESS_TOKEN_LIFETIME_MINUTES`, `JWT_REFRESH_TOKEN_LIFETIME_DAYS` | Token lifetimes (defaults: 15 min, 7 days) |
| Email | `EMAIL_HOST`, `EMAIL_PORT`, `EMAIL_HOST_USER`, `EMAIL_HOST_PASSWORD`, `EMAIL_USE_TLS`, `DEFAULT_FROM_EMAIL` | SMTP server (MailHog in dev, real SMTP in prod) |
| App / CORS / Ops | `FRONTEND_URL`, `CORS_ALLOWED_ORIGINS`, `SENTRY_DSN` | Verification/reset link base URL, allowed browser origins, Sentry DSN |
| Host ports (Compose) | `POSTGRES_HOST_PORT`, `REDIS_HOST_PORT`, `WEB_HOST_PORT`, `MAILHOG_SMTP_PORT`, `MAILHOG_UI_PORT` | Avoid port collisions on your host machine |

### Subtle settings quirks to notice

1. **`CELERY_RESULT_BACKEND` mismatch:** `.env.example` defines `CELERY_RESULT_BACKEND=redis://redis:6379/2`, **but** `config/settings/base.py` line 271 hardcodes `CELERY_RESULT_BACKEND = "django-db"` instead of calling `env("CELERY_RESULT_BACKEND")`! So in dev and prod, task results go to PostgreSQL (via `django_celery_results`), not Redis DB 2. Only `config/settings/test.py` overrides it in memory.
2. **List mutation in `production.py` vs safe copy in `development.py`:** `development.py` builds a new list (`INSTALLED_APPS = INSTALLED_APPS + [...]`), whereas `production.py` calls `MIDDLEWARE.insert(1, ...)` directly on the list imported from `base.py` (works here because only one settings module loads per process, though copying is cleaner).
3. **`config/settings/__init__.py`** is intentionally empty — it just makes `config/settings` a Python package.

## Do

1. Open `manage.py`, `config/__init__.py`, `config/celery.py`, and `config/settings/base.py` in your editor to skim the full files alongside the excerpts below.
2. Compare `.env.example` variable names with `config/settings/base.py` — check which variables use `env(...)` with a default versus without one.
3. Optional read-only check of `CELERY_RESULT_BACKEND` across the repo (PowerShell):

```powershell
Select-String -Path config\settings\*.py,.env.example -Pattern "CELERY_RESULT_BACKEND"
```

## Check

Your `Select-String` output (verified against the files we inspected) should show:
- `.env.example`: `CELERY_RESULT_BACKEND=redis://redis:6379/2`
- `config\settings\base.py`: `CELERY_RESULT_BACKEND = "django-db"`
- `config\settings\test.py`: sets `os.environ.setdefault("CELERY_RESULT_BACKEND", "cache+memory://")` (which `base.py` ignores because `base.py` hardcodes `"django-db"`!).

## Line by line

### Piece 1 — `manage.py` (CLI entrypoint)

<!-- source: manage.py:1-21 -->
```python
#!/usr/bin/env python
"""Django management entrypoint."""
from __future__ import annotations

import os
import sys


def main() -> None:
    os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings.development")
    try:
        from django.core.management import execute_from_command_line
    except ImportError as exc:
        raise ImportError(
            "Couldn't import Django. Is it installed and on PYTHONPATH?"
        ) from exc
    execute_from_command_line(sys.argv)


if __name__ == "__main__":
    main()
```

- **Line 10:** `os.environ.setdefault(...)` picks `config.settings.development` *only if* `DJANGO_SETTINGS_MODULE` is not already set. In production or CI, the env var overrides this cleanly.
- **Line 17:** Passes `sys.argv` (e.g., `["manage.py", "migrate"]`) straight to Django's command dispatcher.

### Piece 2 — `config/__init__.py` & `config/celery.py`

<!-- source: config/__init__.py:1-4 -->
```python
"""Project package. Eagerly imports the Celery app so @shared_task works at startup."""
from .celery import app as celery_app

__all__ = ("celery_app",)
```

- **Line 2:** Importing `celery_app` when Django loads `config` guarantees every `@shared_task` decorator across `apps/*/tasks.py` attaches to the configured Celery app immediately.

<!-- source: config/celery.py:13-23 -->
```python
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings.development")

app = Celery("saas_backend")
app.config_from_object("django.conf:settings", namespace="CELERY")
app.autodiscover_tasks()


@app.task(bind=True, name="debug.ping")
def ping(self) -> str:  # pragma: no cover - debugging helper
    """Smoke-test task. Returns 'pong'."""
    return "pong"
```

- **Line 15:** `namespace="CELERY"` tells Celery to read only Django settings starting with `CELERY_` (like `CELERY_BROKER_URL`).
- **Line 16:** `autodiscover_tasks()` scans every app in `INSTALLED_APPS` for a `tasks.py` module automatically.
- **Lines 19–22:** A simple smoke-test task (`debug.ping`) returning `"pong"` to verify worker connectivity.

### Piece 3 — `config/wsgi.py` & `config/asgi.py`

<!-- source: config/wsgi.py:1-10 -->
```python
"""WSGI entrypoint for gunicorn/uWSGI."""
from __future__ import annotations

import os

from django.core.wsgi import get_wsgi_application

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings.production")

application = get_wsgi_application()
```

- **Lines 8–10:** Defaults to `config.settings.production` (safe default if Gunicorn starts without the env var!). `config/asgi.py` mirrors this with `get_asgi_application()`.

### Piece 4 — `config/settings/base.py` (env loading, DB, cache, Celery)

<!-- source: config/settings/base.py:17-31 -->
```python
BASE_DIR = Path(__file__).resolve().parent.parent.parent

env = environ.Env(
    DJANGO_DEBUG=(bool, False),
    DJANGO_ALLOWED_HOSTS=(list, ["localhost", "127.0.0.1"]),
    CORS_ALLOWED_ORIGINS=(list, []),
    EMAIL_USE_TLS=(bool, False),
    JWT_ACCESS_TOKEN_LIFETIME_MINUTES=(int, 15),
    JWT_REFRESH_TOKEN_LIFETIME_DAYS=(int, 7),
)

# Read .env if present (development convenience; production uses real env vars)
env_file = BASE_DIR / ".env"
if env_file.exists():
    environ.Env.read_env(str(env_file))
```

- **Line 17:** Three `.parent` hops from `config/settings/base.py` reach the repository root (`saas-backend-api/`).
- **Lines 19–26:** `django-environ` casts text env vars into Python `bool`, `list`, and `int`, defaulting `DJANGO_DEBUG` to `False` (fail-safe!).
- **Lines 29–31:** Loads `.env` only if it exists on disk. Remember `.gitignore` keeps `.env` out of Git so real secrets never get committed.

<!-- source: config/settings/base.py:121-134 -->
```python
DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.postgresql",
        "NAME": env("POSTGRES_DB"),
        "USER": env("POSTGRES_USER"),
        "PASSWORD": env("POSTGRES_PASSWORD"),
        "HOST": env("POSTGRES_HOST"),
        "PORT": env("POSTGRES_PORT"),
        "CONN_MAX_AGE": 60,
        "OPTIONS": {
            "connect_timeout": 5,
        },
    }
}
```

- **Line 129:** `CONN_MAX_AGE: 60` keeps each PostgreSQL connection open for up to 60 seconds so Django reuses it across requests instead of opening a brand-new connection every time.
- **Line 131:** `connect_timeout: 5` gives up after 5 seconds if PostgreSQL is unreachable, instead of hanging worker threads forever.

<!-- source: config/settings/base.py:139-151 -->
```python
REDIS_URL = env("REDIS_URL")
CACHES = {
    "default": {
        "BACKEND": "django_redis.cache.RedisCache",
        "LOCATION": REDIS_URL,
        "OPTIONS": {
            "CLIENT_CLASS": "django_redis.client.DefaultClient",
            "IGNORE_EXCEPTIONS": True,
        },
        "KEY_PREFIX": "saas",
    }
}
DJANGO_REDIS_IGNORE_EXCEPTIONS = True
```

- **Lines 146 & 151:** `IGNORE_EXCEPTIONS = True` keeps the API alive even if Redis briefly drops (throttling degrades open rather than crashing every endpoint with HTTP 500). Notice the trade-off: during a Redis outage, rate limiting stops blocking bursts.

<!-- source: config/settings/base.py:190-220 -->
```python
REST_FRAMEWORK = {
    "DEFAULT_AUTHENTICATION_CLASSES": (
        "rest_framework_simplejwt.authentication.JWTAuthentication",
        "apps.api_keys.authentication.APIKeyAuthentication",
    ),
    "DEFAULT_PERMISSION_CLASSES": (
        "rest_framework.permissions.IsAuthenticated",
    ),
    "DEFAULT_THROTTLE_CLASSES": (
        "apps.common.throttling.PlanScopedUserThrottle",
        "rest_framework.throttling.AnonRateThrottle",
    ),
    "DEFAULT_THROTTLE_RATES": {
        "anon": "30/min",
        "plan_free": "60/min",
        "plan_pro": "600/min",
        "plan_enterprise": "6000/min",
    },
    "DEFAULT_PAGINATION_CLASS": "apps.common.pagination.DefaultPagination",
    "PAGE_SIZE": 25,
    "DEFAULT_FILTER_BACKENDS": (
        "django_filters.rest_framework.DjangoFilterBackend",
        "rest_framework.filters.OrderingFilter",
        "rest_framework.filters.SearchFilter",
    ),
    "DEFAULT_SCHEMA_CLASS": "drf_spectacular.openapi.AutoSchema",
    "EXCEPTION_HANDLER": "apps.common.exception_handler.custom_exception_handler",
    "DEFAULT_VERSIONING_CLASS": "rest_framework.versioning.URLPathVersioning",
    "DEFAULT_VERSION": "v1",
    "ALLOWED_VERSIONS": ["v1"],
}
```

- **Lines 192–195:** Every endpoint accepts **JWT** first, then falls back to **API key** if no Bearer token is present (unless the view overrides `authentication_classes`).
- **Lines 196–198:** **Secure by default** — every view requires authentication unless it explicitly sets `permission_classes = [AllowAny]` (or `[]`).
- **Lines 203–208:** Rate-limit buckets used by `PlanScopedUserThrottle` and `AnonRateThrottle`.

<!-- source: config/settings/base.py:270-279 -->
```python
CELERY_BROKER_URL = env("CELERY_BROKER_URL")
CELERY_RESULT_BACKEND = "django-db"
CELERY_CACHE_BACKEND = "default"
CELERY_TIMEZONE = TIME_ZONE
CELERY_TASK_SERIALIZER = "json"
CELERY_RESULT_SERIALIZER = "json"
CELERY_ACCEPT_CONTENT = ["json"]
CELERY_TASK_TIME_LIMIT = 5 * 60
CELERY_TASK_SOFT_TIME_LIMIT = 4 * 60
CELERY_BEAT_SCHEDULER = "django_celery_beat.schedulers:DatabaseScheduler"
```

- **Line 271:** Hardcoded `"django-db"` ignores `CELERY_RESULT_BACKEND` from `.env.example`!
- **Lines 274–276:** Only JSON task payloads are allowed (safer than Python `pickle`, which can execute arbitrary code if a broker is compromised).
- **Lines 277–278:** Tasks get a 4-minute soft warning (`SoftTimeLimitExceeded`) and are hard-killed at 5 minutes so one stuck job can never freeze a worker forever.

<!-- source: config/settings/base.py:264-265 -->
```python
CORS_ALLOWED_ORIGINS = env("CORS_ALLOWED_ORIGINS")
CORS_ALLOW_CREDENTIALS = True
```

<!-- source: config/settings/base.py:344-348 -->
```python
SECURE_CONTENT_TYPE_NOSNIFF = True
SECURE_BROWSER_XSS_FILTER = True
X_FRAME_OPTIONS = "DENY"
SESSION_COOKIE_HTTPONLY = True
CSRF_COOKIE_HTTPONLY = True
```

- **Lines 264–265:** Allows only the listed frontend URLs to call the API from a browser, and `CORS_ALLOW_CREDENTIALS = True` lets browsers include cookies or auth headers on those requests.
- **Lines 344–346:** Stops browsers from guessing file types (`nosniff`), turns on legacy browser XSS filtering, and blocks embedding pages inside iframes (`DENY` — stops clickjacking).
- **Lines 347–348:** `HTTPONLY = True` keeps JavaScript from reading session or CSRF cookies.

### Piece 5 — `development.py` & `test.py` highlights

<!-- source: config/settings/development.py:1-20 -->
```python
"""Development settings."""
from __future__ import annotations

from .base import *  # noqa: F401,F403
from .base import INSTALLED_APPS, MIDDLEWARE  # noqa: F401

DEBUG = True

# Optional debug toolbar (only if package is installed and DEBUG)
try:
    import debug_toolbar  # noqa: F401

    INSTALLED_APPS = INSTALLED_APPS + ["debug_toolbar"]
    MIDDLEWARE = ["debug_toolbar.middleware.DebugToolbarMiddleware"] + MIDDLEWARE
    INTERNAL_IPS = ["127.0.0.1"]
except ImportError:
    pass

# Make logging chattier in dev
LOGGING["loggers"]["apps"]["level"] = "DEBUG"  # type: ignore[index]  # noqa: F405
```

- **Lines 10–17:** Wraps `debug_toolbar` in `try/except ImportError`, so dev settings still work if dev-only packages aren't installed.
- **Line 20:** Turns `apps.*` loggers up to `DEBUG` while keeping Django core quiet at `INFO`.

`config/settings/test.py` (we avoid quoting its throwaway env default lines directly — open the file yourself to inspect lines 23–40!) does five smart things before/after importing `base`:
1. Loads `.env` first if present (lines 23–25), so a developer's custom Postgres port wins.
2. Uses `os.environ.setdefault(...)` for every required setting (lines 29–40) so CI and fresh clones can run `pytest` without a `.env` file.
3. Switches `PASSWORD_HASHERS` to fast `MD5PasswordHasher` (line 47) so tests creating dozens of users don't wait on slow Argon2.
4. Enables `CELERY_TASK_ALWAYS_EAGER = True` and `CELERY_TASK_EAGER_PROPAGATES = True` (lines 50–51), plus in-memory email (`locmem.EmailBackend`, line 54) and `LocMemCache` (lines 60–64).
5. Clears `REST_FRAMEWORK["DEFAULT_THROTTLE_CLASSES"] = ()` (line 57) so tests never trip rate limits.

*(We cover `config/settings/production.py` in detail in Part 7.2 alongside Nginx and Gunicorn.)*

## If it didn't work

| You see | It means | Fix |
|---|---|---|
| `ImproperlyConfigured: Set the POSTGRES_DB environment variable` | You ran `manage.py` with `development` settings without creating `.env` or exporting variables. | Copy `.env.example` to `.env` (for local runs, set `POSTGRES_HOST=localhost`). |
| Celery results don't appear in Redis DB 2 | `config/settings/base.py:271` hardcodes `CELERY_RESULT_BACKEND = "django-db"`. | Check the `django_celery_results` tables in Django Admin instead, or note this as a known config mismatch. |
| Tests pass even though Redis isn't running | `test.py` swaps cache to `LocMemCache` and `CELERY_TASK_ALWAYS_EAGER = True`. | Remember: passing `pytest` does **not** test real Redis connectivity or real Celery worker serialization. |

## Quiz

1. Why does `config/settings/test.py` call `os.environ.setdefault(...)` *before* `from .base import *` instead of after?
2. Why does `config/settings/base.py` set `CELERY_ACCEPT_CONTENT = ["json"]`?
3. What happens if `REDIS_URL` is temporarily unreachable while serving an API request in production?

---

**Previous:** [Part 2 Index](README.md) · **Next:** [2.2 · Root URLs and OpenAPI docs](02-root-urls-and-openapi.md)

<details><summary>Quiz answers</summary>

1. `base.py` calls `env("...")` at import time. If those variables aren't set *before* `from .base import *`, Python crashes with `ImproperlyConfigured` before reaching the rest of `test.py`.
2. JSON accepts only simple data (strings, numbers, lists, dicts, booleans, null). Allowing `pickle` risks arbitrary code execution if anyone injects a malicious message into the Redis broker.
3. Because `IGNORE_EXCEPTIONS = True` (and `DJANGO_REDIS_IGNORE_EXCEPTIONS = True`), cache errors are swallowed rather than raising HTTP 500 — keeping the API online, though rate limiting temporarily stops enforcing limits.

</details>
