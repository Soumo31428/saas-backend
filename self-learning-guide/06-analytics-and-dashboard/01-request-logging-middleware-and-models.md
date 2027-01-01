# 6.1 · Request Logging Middleware and Models

**Time:** 25 min · **Before this:** [Part 6 Index](README.md) · **Part:** [Part 6](README.md)

**You will learn:**
- Why `analytics` separates raw append-only **`RequestLog`** rows from pre-aggregated **`DailyUsage`** **rollup** rows
- How `RequestAnalyticsMiddleware` logs traffic and increments usage quotas *without* ever breaking a successful API response
- Three real subtleties inside `apps/analytics/middleware.py`

## Read

Think of a cash register at a coffee shop:
- **`RequestLog`** is the **receipt tape** (append-only: one row per API request, recording user, optional API key, method, path, status code, response time, IP, and user agent). It grows fast, so a real deployment eventually purges old rows.
- **`DailyUsage`** is the **end-of-day ledger** (one **rollup** row per user per date: `request_count`, `error_count`, `avg_response_ms`). Even after deleting old receipt tapes, monthly charts remain tiny and fast!

Notice `on_delete=models.SET_NULL` on `RequestLog.user` and `RequestLog.api_key` (deleting a key or user keeps anonymous audit rows intact) vs `on_delete=models.CASCADE` on `DailyUsage.user` (deleting a user deletes their personal rollup rows).

### Three real subtleties in `RequestAnalyticsMiddleware`

1. **`response_ms` is always `0` (`middleware.py:58`)**: As we saw in Lesson 3.3, `RequestAnalyticsMiddleware` sits *inside* `RequestLoggingMiddleware` in `config/settings/base.py:95-96`, so `getattr(request, "_duration_ms", 0)` runs *before* `RequestLoggingMiddleware` writes `_duration_ms`!
2. **Dead schema-skip check (`middleware.py:32`)**: Checks `if request.path.startswith("/api/v1/") and request.path.endswith(("/schema/", "/docs/", "/redoc/")):`, yet `config/urls.py:38-40` mounts those at `/api/schema/`, `/api/docs/`, and `/api/redoc/` (already skipped by line 28!).
3. **Silent quota swallowing & `request.auth` check (`middleware.py:50, 68-73`)**:
   - Calling `record_request(user)` inside a bare `try ... except Exception: pass` ensures analytics never crashes a completed response—and means `QuotaExceeded` raised *after* the view runs does **not** actually block the request! (Contrary to the comment saying enforcement happens up-front via a throttle, the current throttle checks *requests per minute*, not monthly `request_quota`!)
   - On line 50, `getattr(request, "auth", None)` runs on Django's `HttpRequest` object rather than DRF's wrapped `Request` object—worth checking live once you run the server to verify whether `RequestLog.api_key` is populated on API-key requests!

## Do

1. Read `apps/analytics/models.py` and `apps/analytics/middleware.py` below.
2. Compare `config/settings/base.py:95-96` with `apps/analytics/middleware.py:58`.
3. Note which `RequestLog` fields are truncated before insert (`path[:512]`, `user_agent[:512]`) so huge URLs/headers cannot trigger DB string-length crashes.

## Check

You can confirm from static inspection:
- `DailyUsage` has a unique constraint on `("user", "date")` named `uniq_daily_usage_per_user_per_day`.
- Any authenticated request to `/api/v1/...` (even a dashboard GET itself—as `tests/test_dashboard.py:30` explicitly confirms!) creates a `RequestLog` row.
- Failed/anonymous requests (like `401` on invalid API key) are skipped on line 36.

## Line by line

### Piece 1: `apps/analytics/models.py`

<!-- source: apps/analytics/models.py:1-69 -->
```python
"""Analytics models: append-only request log + pre-aggregated daily rollup."""
from __future__ import annotations

from django.conf import settings
from django.db import models

from apps.common.models import BaseModel


class RequestLog(BaseModel):
    """Per-request audit log. Append-only. Hot table — keep narrow.

    Retention is application-policy: a periodic Celery task can purge rows
    older than N days; the daily rollup preserves history.
    """

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="request_logs",
    )
    api_key = models.ForeignKey(
        "api_keys.APIKey",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="request_logs",
    )
    method = models.CharField(max_length=8)
    path = models.CharField(max_length=512)
    status_code = models.PositiveSmallIntegerField()
    response_ms = models.PositiveIntegerField(default=0)
    ip_address = models.GenericIPAddressField(null=True, blank=True)
    user_agent = models.CharField(max_length=512, blank=True)

    class Meta:
        db_table = "analytics_request_log"
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["user", "created_at"]),
            models.Index(fields=["api_key", "created_at"]),
            models.Index(fields=["status_code"]),
        ]


class DailyUsage(BaseModel):
    """Daily rollup, one row per user per day. Read by dashboard."""

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="daily_usage",
    )
    date = models.DateField(db_index=True)
    request_count = models.PositiveIntegerField(default=0)
    error_count = models.PositiveIntegerField(default=0)
    avg_response_ms = models.PositiveIntegerField(default=0)

    class Meta:
        db_table = "analytics_daily_usage"
        ordering = ["-date"]
        constraints = [
            models.UniqueConstraint(
                fields=["user", "date"], name="uniq_daily_usage_per_user_per_day"
            ),
        ]
        indexes = [models.Index(fields=["user", "date"])]
```

- **Line 25** · Uses string reference `"api_keys.APIKey"` instead of importing `APIKey` at the top, avoiding circular imports across apps!
- **Lines 41–45** · Composite indexes on `(user, created_at)` and `(api_key, created_at)` keep per-user recent/range queries fast even as `RequestLog` grows large.
- **Lines 64–68** · Guarantees exactly one rollup row per `(user, date)` so re-running the nightly rollup updates in place instead of doubling counts.

### Piece 2: `apps/analytics/middleware.py`

<!-- source: apps/analytics/middleware.py:1-73 -->
```python
"""Analytics request-recording middleware.

Runs after all auth/permission middleware. Logs API requests to RequestLog
and increments the user's subscription quota. Failures are swallowed so a
broken analytics path can never break the API.
"""
from __future__ import annotations

import logging
from collections.abc import Callable

from django.http import HttpRequest, HttpResponse

from apps.common.utils import client_ip

logger = logging.getLogger(__name__)

API_PREFIXES = ("/api/v1/",)


class RequestAnalyticsMiddleware:
    def __init__(self, get_response: Callable[[HttpRequest], HttpResponse]) -> None:
        self.get_response = get_response

    def __call__(self, request: HttpRequest) -> HttpResponse:
        response = self.get_response(request)

        if not request.path.startswith(API_PREFIXES):
            return response

        # Skip schema/docs
        if request.path.startswith("/api/v1/") and request.path.endswith(("/schema/", "/docs/", "/redoc/")):
            return response

        user = getattr(request, "user", None)
        if not user or not user.is_authenticated:
            return response

        try:
            self._record(request, response, user)
        except Exception:  # pragma: no cover
            logger.exception("Failed to record analytics for %s %s", request.method, request.path)

        return response

    def _record(self, request: HttpRequest, response: HttpResponse, user) -> None:
        from apps.analytics.models import RequestLog
        from apps.api_keys.models import APIKey

        api_key = request.auth if isinstance(getattr(request, "auth", None), APIKey) else None

        RequestLog.objects.create(
            user=user,
            api_key=api_key,
            method=request.method or "",
            path=request.path[:512],
            status_code=response.status_code,
            response_ms=getattr(request, "_duration_ms", 0),
            ip_address=client_ip(request) or None,
            user_agent=request.META.get("HTTP_USER_AGENT", "")[:512],
        )

        # Record against the subscription quota (don't fail the response if over —
        # the actual quota enforcement happens up-front via the throttle / a
        # service-level check; this is for accounting).
        from apps.subscriptions.services import record_request

        try:
            record_request(user)
        except Exception:
            # Quota errors during write-back are intentionally swallowed: by
            # the time we reach this middleware the response is already sent.
            pass
```

- **Lines 39–42** · Fail-open observability: a bug or DB blip in analytics logs the exception and still returns the user's real API response.
- **Line 58** · Always `0` in the current `MIDDLEWARE` order!
- **Lines 68–73** · Note the comment says quota enforcement happens up front—in reality, `PlanScopedUserThrottle` only enforces *requests per minute*, while `record_request` is the only caller checking `plan.request_quota` (and its `QuotaExceeded` is swallowed right here!).

## If it didn't work

| You see | It means | Fix |
| --- | --- | --- |
| `RequestLog` stays empty after hitting `/health/` or `/api/docs/` | Line 28 skips every path outside `/api/v1/`. | Intentional—only versioned API endpoints are logged. |
| Free user passes `1,000` monthly requests without receiving `429 quota_exceeded` | `record_request` runs inside `RequestAnalyticsMiddleware` *after* the view ran, and lines 70–73 swallow `QuotaExceeded`. | Real architectural finding! Up-front quota enforcement would have to run *before* the view. |

## Quiz

1. Why does `RequestLog` use `on_delete=models.SET_NULL` for `user` and `api_key`, while `DailyUsage` uses `on_delete=models.CASCADE`?
2. Why does `RequestLog.response_ms` silently record `0` on real requests?
3. Does `RequestAnalyticsMiddleware` currently stop a Free user from exceeding their 1,000-request monthly quota?

---

**Previous:** [Part 6 Index](README.md) · **Next:** [6.2 · Aggregation Selectors and Rollups](02-aggregation-selectors-and-rollups.md)

<details><summary>Quiz answers</summary>

1. `RequestLog` is an append-only audit log—keeping rows with `user=None` or `api_key=None` preserves historical traffic audits even after a key or account is deleted. `DailyUsage` holds personal dashboard stats, so cascading deletes them when the user is removed.
2. Because `RequestLoggingMiddleware` wraps *outside* `RequestAnalyticsMiddleware` in `config/settings/base.py:95-96`, so `RequestAnalyticsMiddleware` reads `getattr(request, "_duration_ms", 0)` before `RequestLoggingMiddleware` sets it.
3. No. `record_request(user)` is called in middleware *after* the view finishes, and `QuotaExceeded` is swallowed by `except Exception: pass`—while `PlanScopedUserThrottle` only limits requests *per minute*.

</details>
