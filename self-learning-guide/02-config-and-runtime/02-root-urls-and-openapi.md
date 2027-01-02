# 2.2 · Root URLs and OpenAPI Docs

**Time:** 20 minutes · **Before this:** [2.1 · Entrypoints and settings split](01-entrypoints-and-settings-split.md) · **Part:** [Part 2](README.md)

**You will learn:**
- How Django dispatches incoming paths starting from `config/urls.py`.
- How all five API app routers mount under `/api/v1/`.
- How `/health/`, `/admin/`, `/api/schema/`, `/api/docs/`, and `/api/redoc/` work.

## Read

Think of `config/urls.py` as the **switchboard operator** at the front door. Every single HTTP request checks this list from top to bottom and stops at the first matching pattern. The remaining part of the path is then handed off to the included app's `urls.py`.

For example, when someone hits `POST /api/v1/api-keys/<uuid>/rotate/`:
1. `config/urls.py` strips `api/v1/` and enters `api_v1_patterns`.
2. `api_v1_patterns` strips `api-keys/` and includes `apps.api_keys.urls`.
3. `apps/api_keys/urls.py` matches `<uuid:key_id>/rotate/` and calls `APIKeyRotateView`.

### OpenAPI 3 (Swagger UI & Redoc)

**OpenAPI** is a standard JSON/YAML blueprint describing every endpoint, request body, response field, and auth header. `drf-spectacular` inspects DRF views, serializers, and `@extend_schema(...)` decorators to **generate** this schema automatically at `/api/schema/`, then renders two interactive browser views:
- **Swagger UI** (`/api/docs/`) — lets you click "Try it out" in the browser (see `docs/screenshots/api-docs-swagger.png`).
- **Redoc** (`/api/redoc/`) — clean reading documentation with sample payloads (see `docs/screenshots/api-redoc.png`).

Note the important difference: `/api/schema/`, `/api/docs/`, and `/api/redoc/` live under `/api/`, **not** `/api/v1/`. Keep that in mind for Part 6 when we read `RequestAnalyticsMiddleware`!

## Do

1. Open `config/urls.py` (only 49 lines) and trace where each of the 7 apps goes:
   - Which 5 apps have routes in `api_v1_patterns`?
   - Which 2 apps do **not** have a `urls.py`?
2. Open `docs/screenshots/api-docs-swagger.png` and `docs/screenshots/api-redoc.png` in your editor/viewer to preview the generated OpenAPI UI without needing Docker running.

## Check

You should verify:
- Five apps are routed: `authentication`, `users`, `subscriptions`, `api_keys`, `dashboard`.
- Two apps have no `urls.py`: `common` (shared utilities) and `analytics` (middleware + models + selectors + tasks, displayed through `dashboard`).
- `health()` sits outside `/api/v1/` so load balancers can ping `/health/` without auth or analytics logging.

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

- **Lines 19–21:** `health()` is a plain Django view (not DRF!). Why? It skips DRF auth, permissions, throttling, and serialization overhead so Kubernetes/Nginx liveness probes get an instant `{"status": "ok"}`. Notice the trade-off: it checks only that the Python web process is alive—it does **not** ping PostgreSQL or Redis!
- **Lines 24–30:** Groups all versioned API routes into `api_v1_patterns`, keeping `urlpatterns` tidy.
- **Line 36:** `include((api_v1_patterns, "v1"), namespace="v1")` registers the `v1` URL namespace so reverse lookups like `reverse("v1:users:me")` work unambiguously when `v2` is added later.
- **Lines 38–40:** `SpectacularSwaggerView` and `SpectacularRedocView` fetch the OpenAPI JSON/YAML from the named URL `"schema"`.
- **Lines 43–49:** Mounts Django Debug Toolbar only when `DEBUG` is `True` and the optional package is installed.

## If it didn't work

| You see | It means | Fix |
|---|---|---|
| A plain HTML 404 page on `/api/v1/does-not-exist/` instead of JSON `{"error": ...}` | Django's URL resolver failed before reaching any DRF view, so DRF's `custom_exception_handler` never ran. | Check the exact path against `config/urls.py` and the app's `urls.py` (including trailing slash `/`). |
| Missing `/__debug__/` routes | `DEBUG` is `False` (production/test) or `django-debug-toolbar` isn't installed. | Only expected in development with `requirements/development.txt`. |
| Swagger "Authorize" button missing `X-API-Key` | `SPECTACULAR_SETTINGS["APPEND_COMPONENTS"]` or `apps/api_keys/schema.py` wasn't loaded. | Check `config/settings/base.py:242-257` and `apps/api_keys/apps.py`. |

## Quiz

1. Why is `health()` written as a plain Django function returning `JsonResponse` instead of a DRF `APIView`?
2. If PostgreSQL crashes while Gunicorn keeps running, what does `GET /health/` still return? Why?
3. What URL prefix triggers `apps.api_keys.urls`, and why doesn't `apps/analytics` appear in `config/urls.py`?

---

**Previous:** [2.1 · Entrypoints and settings split](01-entrypoints-and-settings-split.md) · **Next:** [2.3 · Docker, scripts, Makefile, and local run](03-docker-scripts-and-local-run.md)

<details><summary>Quiz answers</summary>

1. It avoids DRF authentication, permissions (`IsAuthenticated` default!), throttling, and schema processing, keeping the liveness probe ultra-fast and public.
2. It still returns HTTP 200 `{"status": "ok"}`, because `health()` never queries PostgreSQL or Redis—it only proves the web server process is responding.
3. `/api/v1/api-keys/`. `apps/analytics` exposes no direct endpoints of its own; its middleware records traffic silently, and `apps/dashboard` serves its aggregated queries.

</details>
