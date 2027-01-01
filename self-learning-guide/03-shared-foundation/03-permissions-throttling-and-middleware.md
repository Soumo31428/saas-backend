# 3.3 · Permissions, Throttling, and Middleware

**Time:** 35 min · **Before this:** [3.2 · Exceptions, Error Envelopes, and Pagination](02-exceptions-responses-and-pagination.md) · **Part:** [Part 3](README.md)

**You will learn:**
- All five **RBAC** permission classes in `apps/common/permissions.py`
- How `PlanScopedUserThrottle` picks Redis rate-limit buckets per plan
- How `RequestIDMiddleware` and `contextvars` tag every log line with the same request ID
- **Real bug #1**: why `RequestLoggingMiddleware` sets `request._duration_ms` too late for analytics

## Read

Three cross-cutting concerns live here:

1. **RBAC (Role-Based Access Control)** (`apps/common/permissions.py`): checks *what* a logged-in user is allowed to touch (`admin`, `staff`, verified email, object owner, or read-only HTTP verb). DRF lets views combine permissions with bitwise `&` (AND) and `|` (OR).
2. **Throttling / rate limiting** (`apps/common/throttling.py`): stops bursts of traffic using Redis counters keyed by `throttle_plan_<slug>_<user_pk>` (falling back to `AnonRateThrottle`'s `30/min` for anonymous callers). Remember from Lesson 2.1: `config/settings/test.py` turns throttling off during tests.
3. **Request tracing & access logging** (`apps/common/middleware.py`): assigns every request a unique ID (reusing an incoming `X-Request-ID` header if present, otherwise generating a UUID hex string), attaches it to a Python **`contextvars.ContextVar`** (request-isolated storage so every `logger.info(...)` call anywhere in that request automatically gets `req=<id>` without passing `request` around!), logs method/path/status/duration, and returns `X-Request-ID` on the response.

### Spot the real middleware-order bug!

Look back at `config/settings/base.py:94-97`:

```text
Request  --> RequestIDMiddleware
         --> RequestLoggingMiddleware       (records start time)
         --> RequestAnalyticsMiddleware     (does nothing on way in)
         --> SubscriptionContextMiddleware
         --> View
         <-- SubscriptionContextMiddleware
         <-- RequestAnalyticsMiddleware     (reads request._duration_ms -> 0!)
         <-- RequestLoggingMiddleware       (sets request._duration_ms -> TOO LATE!)
         <-- RequestIDMiddleware            (resets contextvar, sets X-Request-ID)
```

Because `RequestLoggingMiddleware` is *outside* `RequestAnalyticsMiddleware`, `RequestAnalyticsMiddleware`'s post-view code reads `request._duration_ms` **before** line 74 of `apps/common/middleware.py` ever sets it—so `RequestLog.response_ms` silently gets `0`!

## Do

1. Read all three excerpts below (`permissions.py`, `throttling.py`, `middleware.py`).
2. Compare `apps/common/middleware.py:74` against `config/settings/base.py:95-96`.
3. Predict what `PlanScopedUserThrottle.get_cache_key` returns for:
   - An anonymous request (`request.user.is_authenticated == False`)
   - A Pro user making a JWT API call right now (remember `SubscriptionContextMiddleware` runs before DRF JWT auth—we will inspect `SubscriptionContextMiddleware` in Lesson 5.2!)

## Check

- Anonymous request → `get_cache_key` returns `None`, so `PlanScopedUserThrottle` skips it and `AnonRateThrottle` (`30/min`) handles it.
- Pro user calling via JWT → `request.subscription_plan_slug` is still `"free"` during DRF throttling, so `self.scope` becomes `"plan_free"` (`60/min`) instead of `"plan_pro"` (`600/min`)! (If a user is authenticated via Django session cookies, e.g., browsable API, middleware sees `request.user` and selects `"plan_pro"`.)

## Line by line

### Piece 1: `apps/common/permissions.py`

<!-- source: apps/common/permissions.py:1-63 -->
```python
"""Reusable RBAC permission classes.

Composable: combine with bitwise `&` / `|` in views, e.g.
    permission_classes = [IsAuthenticated & (IsAdmin | IsStaff)]
"""
from __future__ import annotations

from typing import Any

from rest_framework.permissions import BasePermission
from rest_framework.request import Request
from rest_framework.views import APIView


class IsAuthenticatedAndVerified(BasePermission):
    """Authenticated user whose email is verified."""

    message = "Email verification required."

    def has_permission(self, request: Request, view: APIView) -> bool:
        user = request.user
        return bool(user and user.is_authenticated and getattr(user, "is_verified", False))


class IsAdmin(BasePermission):
    """User has the Admin role."""

    message = "Admin role required."

    def has_permission(self, request: Request, view: APIView) -> bool:
        user = request.user
        return bool(user and user.is_authenticated and getattr(user, "role", None) == "admin")


class IsStaffOrAbove(BasePermission):
    """User is Staff or Admin."""

    message = "Staff or Admin role required."

    def has_permission(self, request: Request, view: APIView) -> bool:
        user = request.user
        return bool(
            user
            and user.is_authenticated
            and getattr(user, "role", None) in {"admin", "staff"}
        )


class IsOwner(BasePermission):
    """Object-level: the requesting user owns the object (by `user` attribute)."""

    message = "You do not own this resource."

    def has_object_permission(self, request: Request, view: APIView, obj: Any) -> bool:
        owner = getattr(obj, "user", None) or getattr(obj, "owner", None)
        return owner is not None and owner == request.user


class ReadOnly(BasePermission):
    """Allows GET/HEAD/OPTIONS regardless."""

    def has_permission(self, request: Request, view: APIView) -> bool:
        return request.method in {"GET", "HEAD", "OPTIONS"}
```

- **Line 4** · Note the tiny docstring typo: the example mentions `IsStaff`, whereas the class actually defined below is `IsStaffOrAbove`.
- **Lines 15–46** · View-level permissions (`has_permission`). `getattr(..., None)` avoids `AttributeError` if Django's `AnonymousUser` lacks `role` or `is_verified`.
- **Lines 49–56** · Object-level permission (`has_object_permission`): runs only when a view calls `self.check_object_permissions(request, obj)` (DRF generic views do this automatically; plain `APIView`s must call it explicitly).
- **Note**: Only `IsStaffOrAbove` is actively used in views right now (`UserListView` and the three staff dashboard views). The other four classes are reusable building blocks ready for future endpoints.

### Piece 2: `apps/common/throttling.py`

<!-- source: apps/common/throttling.py:1-40 -->
```python
"""Plan-aware throttling.

Each request scopes to the user's current plan slug. Rates are defined in
`REST_FRAMEWORK.DEFAULT_THROTTLE_RATES` as `plan_free`, `plan_pro`,
`plan_enterprise`, etc.
"""
from __future__ import annotations

from typing import Any

from rest_framework.request import Request
from rest_framework.throttling import SimpleRateThrottle


class PlanScopedUserThrottle(SimpleRateThrottle):
    """Rate-limit authenticated users by their subscription plan.

    Unauthenticated users fall through to other throttles (e.g. AnonRateThrottle).
    """

    cache_format = "throttle_%(scope)s_%(ident)s"
    scope = "plan_free"  # placeholder; overwritten per-request

    def get_cache_key(self, request: Request, view: Any) -> str | None:
        if not request.user or not request.user.is_authenticated:
            return None

        plan_slug = self._user_plan_slug(request)
        self.scope = f"plan_{plan_slug}"
        self.rate = self.get_rate()
        self.num_requests, self.duration = self.parse_rate(self.rate)

        return self.cache_format % {"scope": self.scope, "ident": request.user.pk}

    @staticmethod
    def _user_plan_slug(request: Request) -> str:
        """Resolve the user's plan slug. Falls back to 'free'."""
        # Set by SubscriptionContextMiddleware
        plan_slug = getattr(request, "subscription_plan_slug", None)
        return plan_slug or "free"
```

- **Lines 24–26** · Returns `None` for anonymous callers so DRF does not throttle them twice or crash on `AnonymousUser.pk`.
- **Lines 28–31** · Dynamically switches `self.scope` to `plan_free`, `plan_pro`, or `plan_enterprise` and re-parses the rate string (`"60/min"`) into `(num_requests=60, duration=60)`.
- **Line 33** · Builds the Redis cache key per plan + user ID. (Edge case: if marketing ever adds a brand-new plan slug without adding `plan_<slug>` to `DEFAULT_THROTTLE_RATES`, `get_rate()` will raise `ImproperlyConfigured`!)

### Piece 3: `apps/common/middleware.py`

<!-- source: apps/common/middleware.py:1-75 -->
```python
"""Cross-cutting middleware.

`RequestIDMiddleware` attaches a UUID4 request ID to every request, exposed
both as `request.request_id` and on the response as `X-Request-ID`. Combined
with `RequestIDLogFilter`, every log line within a request carries the same
ID — essential for tracing in production.
"""
from __future__ import annotations

import contextvars
import logging
import time
import uuid
from collections.abc import Callable

from django.http import HttpRequest, HttpResponse

logger = logging.getLogger(__name__)

# Carries the current request ID so RequestIDLogFilter can reach it without
# threading the request through every call site.
_request_id_ctx: contextvars.ContextVar[str] = contextvars.ContextVar(
    "request_id", default="-"
)


class RequestIDLogFilter(logging.Filter):
    """Inject the current request ID into log records as `request_id`."""

    def filter(self, record: logging.LogRecord) -> bool:
        record.request_id = _request_id_ctx.get()
        return True


class RequestIDMiddleware:
    HEADER = "HTTP_X_REQUEST_ID"
    RESPONSE_HEADER = "X-Request-ID"

    def __init__(self, get_response: Callable[[HttpRequest], HttpResponse]) -> None:
        self.get_response = get_response

    def __call__(self, request: HttpRequest) -> HttpResponse:
        request_id = request.META.get(self.HEADER) or uuid.uuid4().hex
        request.request_id = request_id  # type: ignore[attr-defined]
        token = _request_id_ctx.set(request_id)
        try:
            response = self.get_response(request)
        finally:
            _request_id_ctx.reset(token)
        response[self.RESPONSE_HEADER] = request_id
        return response


class RequestLoggingMiddleware:
    """Log each request with method, path, status, and duration."""

    def __init__(self, get_response: Callable[[HttpRequest], HttpResponse]) -> None:
        self.get_response = get_response

    def __call__(self, request: HttpRequest) -> HttpResponse:
        start = time.monotonic()
        response = self.get_response(request)
        duration_ms = int((time.monotonic() - start) * 1000)
        # Skip noisy health/static
        if not request.path.startswith(("/static/", "/health")):
            logger.info(
                "%s %s -> %s in %sms",
                request.method,
                request.path,
                response.status_code,
                duration_ms,
            )
        # Stash duration so analytics middleware can read it
        request._duration_ms = duration_ms  # type: ignore[attr-defined]
        return response
```

- **Lines 22–32** · `default="-"` prevents crashes when logging happens *outside* an HTTP request (like inside Celery workers).
- **Lines 44–48** · `try ... finally: _request_id_ctx.reset(token)` guarantees the previous request's ID never leaks into the next request reused on the same worker thread, even if an exception occurs!
- **Line 61** · Uses `time.monotonic()` instead of `time.time()` because monotonic clocks never jump backward if the server's clock syncs.
- **Line 74** · The ordering bug: sets `_duration_ms` *after* `self.get_response(request)` returns, which is *after* `RequestAnalyticsMiddleware` already finished running.

## If it didn't work

| You see | It means | Fix |
| --- | --- | --- |
| `req=-` in Celery worker logs | `_request_id_ctx` only gets set inside `RequestIDMiddleware` for HTTP requests. | Expected outside HTTP requests. |
| `RequestLog.response_ms` shows `0` | `RequestLoggingMiddleware` sits outside `RequestAnalyticsMiddleware`, so line 74 runs too late. | Understand why—we revisit this in Lesson 6.1 and Capstone 7.4. |
| `KeyError: 'request_id'` in custom Python logging tests | A log handler used `verbose` format without registering `RequestIDLogFilter`. | Check `config/settings/base.py:303-325` to see how the filter is wired. |

## Quiz

1. Why does `RequestIDMiddleware` wrap `self.get_response(request)` in `try ... finally: _request_id_ctx.reset(token)`?
2. Why does `RequestLoggingMiddleware` use `time.monotonic()` instead of `time.time()`?
3. What would happen if someone created a new `Plan` with `slug="team"` in Django admin without updating `config/settings/base.py`?

---

**Previous:** [3.2 · Exceptions, Error Envelopes, and Pagination](02-exceptions-responses-and-pagination.md) · **Next:** [Part 4 · Users and Auth](../04-users-and-auth/README.md)

<details><summary>Quiz answers</summary>

1. Worker threads handle many requests one after another. Resetting inside `finally` guarantees the request ID is always cleaned up—even if the view raises an exception—so log lines for later requests never carry a stale ID.
2. `time.time()` reads wall-clock time, which can jump forward or backward during NTP adjustments. `time.monotonic()` only moves forward at a steady rate, making elapsed-duration math reliable.
3. `PlanScopedUserThrottle` would set `self.scope = "plan_team"` and call `self.get_rate()`, which looks up `"plan_team"` in `REST_FRAMEWORK["DEFAULT_THROTTLE_RATES"]`. Because only `plan_free`, `plan_pro`, and `plan_enterprise` exist there, DRF would raise `ImproperlyConfigured`.

</details>
