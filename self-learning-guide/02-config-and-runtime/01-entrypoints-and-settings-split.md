# 2.1 · Entry Points and Split Settings

**Time:** 25 min · **Before this:** [Part 2 Index](README.md) · **Part:** [Part 2](README.md)

**You will learn:**
- How `config/__init__.py`, `wsgi.py`, `asgi.py`, and `manage.py` boot the app
- Why settings are split into `base.py`, `development.py`, `production.py`, and `test.py`
- Key sections inside `config/settings/base.py` (apps, middleware, DB, cache, DRF, JWT, Celery, logging)
- A real doc-vs-code mismatch on `CELERY_RESULT_BACKEND`

## Read

Instead of one giant settings file full of `if DEBUG: ... else: ...`, this project uses **inherited settings modules**:

- `config/settings/base.py` — shared defaults for every environment.
- `config/settings/development.py` — imports `*` from `base`, sets `DEBUG = True`, tries to add `debug_toolbar`, lowers `apps` log level to `DEBUG`.
- `config/settings/production.py` — imports `*` from `base`, sets `DEBUG = False`, adds HTTPS/HSTS/cookie hardening, WhiteNoise static files, and optional Sentry (covered deeply in Lesson 7.2).
- `config/settings/test.py` — supplies throwaway defaults *before* importing `base` so `pytest` runs without a `.env` file, switches to fast `MD5PasswordHasher`, eager Celery, in-memory email, `LocMemCache`, and **disables throttling**.

### Four ways the project starts

| Entry point | Default `DJANGO_SETTINGS_MODULE` | Used by |
| --- | --- | --- |
| `manage.py` | `config.settings.development` | Local CLI (`runserver`, `migrate`, `seed_plans`) |
| `config/celery.py` | `config.settings.development` | Celery worker & beat |
| `config/wsgi.py` | `config.settings.production` | Gunicorn (**WSGI** = synchronous Python web server interface) |
| `config/asgi.py` | `config.settings.production` | Async servers (**ASGI** = async Python web server interface; defined but unused by `start-prod.sh`) |

Notice `config/__init__.py` imports `celery_app` eagerly whenever Django loads `config`, ensuring `@shared_task` decorators bind to the right Celery instance at startup.

### Key settings and one real mismatch

- **CORS (`CORS_ALLOWED_ORIGINS`)**: tells browsers which frontend origins (like `http://localhost:3000`) are allowed to call this API with credentials.
- **Token TTLs (Time To Live)**: `EMAIL_VERIFICATION_TOKEN_TTL_HOURS = 24` and `PASSWORD_RESET_TOKEN_TTL_HOURS = 1`.
- **Cache fault-tolerance**: `IGNORE_EXCEPTIONS = True` and `DJANGO_REDIS_IGNORE_EXCEPTIONS = True` keep Redis hiccups from crashing the whole API.
- **Doc-vs-code mismatch**: `README.md` and `.env.example` list `CELERY_RESULT_BACKEND=redis://redis:6379/2`, but `config/settings/base.py:271` hardcodes `CELERY_RESULT_BACKEND = "django-db"` (storing results in PostgreSQL via `django_celery_results`). The env var is ignored in dev/prod!

## Do

Working directory: **repository root**.

1. Open `config/settings/base.py` and skim all section banners (`# ----`).
2. Compare `config/settings/development.py` and `config/settings/test.py` (specifically noting why `test.py` sets env defaults *before* `from .base import *`).
3. Verify the `CELERY_RESULT_BACKEND` mismatch with this read-only command:

```powershell
Select-String -Path .env.example, config\settings\base.py, config\settings\test.py -Pattern "CELERY_RESULT_BACKEND"
```

## Check

`Select-String` should show three lines: `.env.example` pointing to `redis://redis:6379/2`, `config/settings/base.py:271` hardcoding `"django-db"`, and `config/settings/test.py:37` setting `"cache+memory://"` (which `base.py` then overrides to `"django-db"` too—another subtle consequence of `from .base import *` running *after* line 37!).

> **Good catch to verify:** Look closely at `config/settings/test.py:37` vs `line 42` (`from .base import *`)! Setting `os.environ.setdefault("CELERY_RESULT_BACKEND", "cache+memory://")` only changes the environment variable, and `base.py` ignores that env var and sets the Python constant `CELERY_RESULT_BACKEND = "django-db"`. Tests still pass because `CELERY_TASK_ALWAYS_EAGER = True` runs tasks inline without a separate backend worker.

## Line by line

### Piece 1: `config/__init__.py` and `config/wsgi.py`

<!-- source: config/__init__.py:1-4 -->
```python
"""Project package. Eagerly imports the Celery app so @shared_task works at startup."""
from .celery import app as celery_app

__all__ = ("celery_app",)
```

<!-- source: config/wsgi.py:1-10 -->
```python
"""WSGI entrypoint for gunicorn/uWSGI."""
from __future__ import annotations

import os

from django.core.wsgi import get_wsgi_application

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings.production")

application = get_wsgi_application()
```

- **`config/__init__.py:2-4`** · Exposing `celery_app` ensures Django loads `config/celery.py` early.
- **`config/wsgi.py:8-10`** · Defaults to **production** settings so Gunicorn never accidentally boots with `DEBUG = True` if an env var is omitted.

### Piece 2: `config/settings/base.py` (environment loading)

<!-- source: config/settings/base.py:17-37 -->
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

# ---------------------------------------------------------------------------
# Core
# ---------------------------------------------------------------------------
SECRET_KEY = env("DJANGO_SECRET_KEY")
DEBUG = env("DJANGO_DEBUG")
```

- **Line 17** · Climbs three folders from `config/settings/base.py` → `config/settings/` → `config/` → repository root (`BASE_DIR`).
- **Lines 19–26** · Declares types and safe defaults (`DJANGO_DEBUG` defaults to `False`!).
- **Lines 29–31** · Reads `.env` only if it exists on disk; real environment variables win over `.env`.
- **Line 36** · Has **no default**: if `DJANGO_SECRET_KEY` is missing, Django refuses to boot immediately (fail-fast).

### Piece 3: `config/settings/base.py` (middleware order & apps)

<!-- source: config/settings/base.py:69-98 -->
```python
LOCAL_APPS = [
    "apps.common",
    "apps.users",
    "apps.authentication",
    "apps.subscriptions",
    "apps.api_keys",
    "apps.analytics",
    "apps.dashboard",
]

INSTALLED_APPS = DJANGO_APPS + THIRD_PARTY_APPS + LOCAL_APPS

# ---------------------------------------------------------------------------
# Middleware (order matters)
# ---------------------------------------------------------------------------
MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "corsheaders.middleware.CorsMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
    # Custom middleware
    "apps.common.middleware.RequestIDMiddleware",
    "apps.common.middleware.RequestLoggingMiddleware",
    "apps.analytics.middleware.RequestAnalyticsMiddleware",
    "apps.subscriptions.middleware.SubscriptionContextMiddleware",
]
```

- **Line 86** · `CorsMiddleware` sits near the top so cross-origin headers are added even to early responses (like redirects or errors).
- **Lines 94–97** · The four custom middlewares. Keep lines 95–97 bookmarked: `RequestLoggingMiddleware` wraps *outside* `RequestAnalyticsMiddleware` (causing `response_ms=0`), and `SubscriptionContextMiddleware` runs before DRF's JWT/API-key auth (causing `subscription_plan_slug` to stay `"free"` for stateless calls).

### Piece 4: `config/settings/base.py` (DRF, JWT, Celery)

<!-- source: config/settings/base.py:190-237 -->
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

# ---------------------------------------------------------------------------
# JWT
# ---------------------------------------------------------------------------
SIMPLE_JWT = {
    "ACCESS_TOKEN_LIFETIME": timedelta(minutes=env("JWT_ACCESS_TOKEN_LIFETIME_MINUTES")),
    "REFRESH_TOKEN_LIFETIME": timedelta(days=env("JWT_REFRESH_TOKEN_LIFETIME_DAYS")),
    "ROTATE_REFRESH_TOKENS": True,
    "BLACKLIST_AFTER_ROTATION": True,
    "UPDATE_LAST_LOGIN": True,
    "ALGORITHM": "HS256",
    "SIGNING_KEY": SECRET_KEY,
    "AUTH_HEADER_TYPES": ("Bearer",),
    "USER_ID_FIELD": "id",
    "USER_ID_CLAIM": "user_id",
    "TOKEN_OBTAIN_SERIALIZER": "apps.authentication.serializers.CustomTokenObtainPairSerializer",
}
```

- **Lines 191–197** · Secure by default! Every DRF view requires authentication (`IsAuthenticated`) and accepts either JWT or API key unless the view explicitly opts out (like `LoginView` or `PlanListView`).
- **Lines 198–207** · Throttle classes and per-minute rates (`30/min` anonymous, `60/600/6000` per plan).
- **Line 216** · Wires every DRF error into our JSON error envelope.
- **Lines 227–236** · Enables refresh rotation + blacklist, updates `last_login` on JWT issue, signs with `HS256` using `SECRET_KEY`, and plugs in `CustomTokenObtainPairSerializer`.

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

- **Line 271** · Hardcodes `"django-db"` instead of reading `env("CELERY_RESULT_BACKEND")`—the mismatch we verified above!
- **Lines 274–276** · Uses JSON serialization instead of Python's `pickle` (safer against untrusted-data attacks).
- **Lines 277–278** · Gives tasks a 4-minute soft warning limit and a 5-minute hard kill limit so stuck jobs do not hang workers forever.

### Piece 5: `config/settings/development.py` and `config/settings/test.py`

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

- **Lines 10–17** · Gracefully enables Django Debug Toolbar only when installed. Notice `INSTALLED_APPS = INSTALLED_APPS + [...]` creates a new list instead of mutating `base.INSTALLED_APPS`.
- **Note on `config/settings/test.py`**: Before importing `base.py`, `test.py` populates throwaway defaults (via `os.environ.setdefault`) for `DJANGO_SECRET_KEY`, PostgreSQL connection variables, Redis, Celery, and email so `pytest` works without a `.env` file. After importing `base.py`, lines 44–64 set `DEBUG = False`, `MD5PasswordHasher` (fast tests), `CELERY_TASK_ALWAYS_EAGER = True`, `locmem.EmailBackend`, empty `DEFAULT_THROTTLE_CLASSES = ()`, and `LocMemCache` (even though its inline comment calls it a "dummy cache").

## If it didn't work

| You see | It means | Fix |
| --- | --- | --- |
| `ImproperlyConfigured` mentioning `DJANGO_SECRET_KEY` or `POSTGRES_DB` | You imported `config.settings.development` without a `.env` file or env vars. | Copy `.env.example` to `.env`, or run tests with `config.settings.test`. |
| Confused why `BASE_DIR` uses `.parent.parent.parent` | `Path(__file__).resolve()` points to the *file* `base.py`, not its folder. | Count upward: `.parent` = `settings/`, second = `config/`, third = repo root. |
| Wondering why `AUTH_USER_MODEL = "users.User"` is set in `base.py:41` | Django defaults to `auth.User`; this project swaps in its custom email-keyed UUID model (`apps/users/models.py`). | Never change `AUTH_USER_MODEL` after initial migrations on a live DB. |

## Quiz

1. Why does `config/settings/base.py:20` default `DJANGO_DEBUG` to `False` instead of `True`?
2. What happens to `CELERY_RESULT_BACKEND` when you set it in `.env` or in `config/settings/test.py:37`?
3. Why is `pytest`'s `config/settings/test.py` able to disable throttling and speed up password hashing without affecting production?

---

**Previous:** [Part 2 Index](README.md) · **Next:** [2.2 · Root URLs and OpenAPI Docs](02-root-urls-and-openapi.md)

<details><summary>Quiz answers</summary>

1. Fail-safe default: if an environment variable is accidentally missing in production, Django stays in non-debug mode instead of leaking stack traces and internal settings to attackers. `development.py` explicitly overrides `DEBUG = True`.
2. `config/settings/base.py:271` hardcodes `CELERY_RESULT_BACKEND = "django-db"`, ignoring the environment variable in both dev/prod and after `test.py` imports `from .base import *`.
3. `pytest.ini` selects `DJANGO_SETTINGS_MODULE = config.settings.test`, while `config/wsgi.py` and `docker-compose.prod.yml` select `config.settings.production`. Settings overrides in `test.py` never load in production.

</details>
