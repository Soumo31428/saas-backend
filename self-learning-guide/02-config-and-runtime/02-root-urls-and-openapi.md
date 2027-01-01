# 2.2 · Root URLs and OpenAPI Docs

**Time:** 20 min · **Before this:** [2.1 · Entry Points and Split Settings](01-entrypoints-and-settings-split.md) · **Part:** [Part 2](README.md)

**You will learn:**
- How Django matches an incoming URL path from `config/urls.py` down to an app's `urls.py`
- Why `/health/` is plain Django instead of DRF
- How `/api/v1/` versioning and OpenAPI schema/Swagger/Redoc endpoints are wired

## Read

`config/urls.py` is the front-desk receptionist of the entire backend. When a request like `POST /api/v1/api-keys/1234.../rotate/` arrives, Django walks `urlpatterns` from top to bottom and stops at the first matching prefix, strips that prefix, and hands the remaining path to the next app's `urls.py`:

```text
/api/v1/api-keys/1234.../rotate/
   |
   +-- matches "api/v1/"      (config/urls.py)
   +-- matches "api-keys/"    (api_v1_patterns)
   +-- matches "<uuid>/rotate/" (apps/api_keys/urls.py -> APIKeyRotateView)
```

### Route groups at the root

| URL prefix | Destination | Auth required? |
| --- | --- | --- |
| `/admin/` | Built-in Django admin site | Django staff session login |
| `/health/` | `health()` returning `{"status": "ok"}` | No (**health check / liveness probe**) |
| `/api/v1/auth/` | `apps/authentication/urls.py` | Mixed (per view) |
| `/api/v1/users/` | `apps/users/urls.py` | Yes |
| `/api/v1/subscriptions/` | `apps/subscriptions/urls.py` | Public plans; others require auth |
| `/api/v1/api-keys/` | `apps/api_keys/urls.py` | Yes |
| `/api/v1/dashboard/` | `apps/dashboard/urls.py` | Yes (system routes require staff/admin) |
| `/api/schema/` | Raw OpenAPI 3 schema YAML/JSON | Default DRF settings (check live!) |
| `/api/docs/` | Interactive Swagger UI reading `/api/schema/` | Browser UI |
| `/api/redoc/` | Redoc documentation reading `/api/schema/` | Browser UI |
| `/__debug__/` | Django Debug Toolbar (only if `DEBUG=True` and installed) | Dev only |

Wait—look at `/health/`: it uses plain `JsonResponse({"status": "ok"})` instead of a DRF `APIView`, so load balancers can probe it fast with zero auth, zero throttling, and zero analytics logging (remember `RequestLoggingMiddleware` skips `/health` too!).

Also note: `apps/common/` and `apps/analytics/` are **not** listed in `api_v1_patterns`. `apps/common/` provides shared utilities, and `apps/analytics/` is read through `apps/dashboard/urls.py`.

## Do

1. Open `config/urls.py` and trace which file handles each of these three URLs:
   - `GET /api/v1/subscriptions/plans/`
   - `POST /api/v1/auth/verify-email/`
   - `GET /api/v1/dashboard/system/overview/`
2. Run a quick read-only search to confirm every app that defines a `urls.py`:

```powershell
Get-ChildItem apps -Recurse -Filter urls.py | Select-Object -ExpandProperty FullName
```

## Check

- Only **5** apps have a `urls.py`: `api_keys`, `authentication`, `dashboard`, `subscriptions`, and `users`.
- `apps/common/` and `apps/analytics/` have no `urls.py`.
- Note for when you run the server later: `SPECTACULAR_SETTINGS` in `config/settings/base.py:242-258` configures `BearerAuth` and `APIKeyAuth`, and `apps/api_keys/schema.py` registers `APIKeyAuthentication` with `drf-spectacular`.

## Line by line

<!-- source: config/urls.py:1-49 -->
```python
"""Root URL configuration.

API endpoints are versioned (/api/v1/...). Schema and docs are exposed at
/api/schema/, /api/docs/ (Swagger UI), /api/redoc/.
"""
from __future__ import annotations

from django.conf import settings
from django.contrib import admin
from django.http import JsonResponse
from django.urls import include, path
from drf_spectacular.views import (
    SpectacularAPIView,
    SpectacularRedocView,
    SpectacularSwaggerView,
)


def health(_request) -> JsonResponse:
    """Liveness probe. Used by load balancers and orchestrators."""
    return JsonResponse({"status": "ok"})


api_v1_patterns = [
    path("auth/", include("apps.authentication.urls")),
    path("users/", include("apps.users.urls")),
    path("subscriptions/", include("apps.subscriptions.urls")),
    path("api-keys/", include("apps.api_keys.urls")),
    path("dashboard/", include("apps.dashboard.urls")),
]

urlpatterns = [
    path("admin/", admin.site.urls),
    path("health/", health, name="health"),
    # API v1
    path("api/v1/", include((api_v1_patterns, "v1"), namespace="v1")),
    # OpenAPI
    path("api/schema/", SpectacularAPIView.as_view(), name="schema"),
    path("api/docs/", SpectacularSwaggerView.as_view(url_name="schema"), name="docs"),
    path("api/redoc/", SpectacularRedocView.as_view(url_name="schema"), name="redoc"),
]

if settings.DEBUG:
    try:
        import debug_toolbar  # noqa: F401

        urlpatterns += [path("__debug__/", include("debug_toolbar.urls"))]
    except ImportError:
        pass
```

- **Lines 19–21** · `_request` has a leading underscore to show the parameter is required by Django but intentionally unused. Returns `{"status": "ok"}` with HTTP `200`—notice it does *not* ping PostgreSQL or Redis, so it is strictly a *liveness* probe (process is alive), not a *readiness* probe.
- **Lines 24–30** · Groups all five API apps under `api_v1_patterns`. Later, a `/api/v2/` can be added beside it without breaking existing v1 clients!
- **Line 36** · Mounts `api_v1_patterns` under `api/v1/` with namespace `"v1"`, so Django's `reverse("v1:users:me")` builds `/api/v1/users/me/`.
- **Lines 38–40** · Exposes the OpenAPI schema and both documentation UIs. Note that they live at `/api/...`, **not** `/api/v1/...`.
- **Lines 42–48** · Adds `/__debug__/` only when `settings.DEBUG` is `True` and `debug_toolbar` is installed—matching `config/settings/development.py`.

## If it didn't work

| You see | It means | Fix |
| --- | --- | --- |
| Requesting `/api/v1/users` (no trailing slash) fails or redirects | Django URL patterns here all end with `/`. | Always include the trailing slash (`/api/v1/users/`). |
| Expecting `/api/v1/docs/` instead of `/api/docs/` | OpenAPI docs are mounted directly at `/api/schema/`, `/api/docs/`, and `/api/redoc/`. | Check `config/urls.py:38-40`. (Analytics middleware actually has a dead check for `/api/v1/.../docs/`—we will see it in Lesson 6.1.) |
| Wondering why `health()` skips database checks | A liveness probe checks whether the Python server responds at all; adding heavy DB checks can trigger restart loops during brief DB blips. | If you ever need a DB readiness probe, add a separate endpoint rather than slowing down `/health/`. |

## Quiz

1. Why is `api_v1_patterns` wrapped in `path("api/v1/", ...)` instead of putting `auth/`, `users/`, etc., directly at `/`?
2. Which two apps inside `apps/` do **not** have a `urls.py`, and where is their functionality reached?
3. What does `health()` check—and what does it *not* check?

---

**Previous:** [2.1 · Entry Points and Split Settings](01-entrypoints-and-settings-split.md) · **Next:** [2.3 · Docker, Requirements, and Startup Scripts](03-docker-scripts-and-local-run.md)

<details><summary>Quiz answers</summary>

1. Grouping routes under `/api/v1/` versions the API cleanly, avoids clashing with `/admin/`, `/health/`, and `/api/docs/`, and lets future breaking changes ship under `/api/v2/`.
2. `apps/common/` (imported as shared helpers/middleware across apps) and `apps/analytics/` (written by middleware and read through `apps/dashboard/views.py`).
3. It checks only that Django can receive an HTTP request and return `{"status": "ok"}`. It does **not** check PostgreSQL, Redis, or Celery worker connectivity.

</details>
