# 6.1 · Request Logging Middleware and Models

**Time:** 30 minutes · **Before this:** [Part 5 Index](../05-subscriptions-and-api-keys/README.md) · **Part:** [Part 6](README.md)

**You will learn:**
- The difference between `RequestLog` (append-only raw event table) and `DailyUsage` (pre-aggregated rollup table).
- How `RequestAnalyticsMiddleware` logs API traffic and records usage quota without ever breaking a response.
- **Three real-world bugs/nuances** hidden in `apps/analytics/middleware.py`.

## Read

Think of `RequestLog` like a **cash register receipt tape**—one row per API call, growing fast all day ("hot table"). Think of `DailyUsage` like the **nightly closing ledger**—just ONE summary row per user per day (`request_count`, `error_count`, `avg_response_ms`). Even after 10 million requests, `DailyUsage` stays tiny and fast for multi-month charts.

Where the analogy stops: `RequestLog` has **no automatic retention purge task yet** (mentioned in `README.md` checklist and the model docstring), so in a busy production app it will grow indefinitely until you add a scheduled Celery delete job.

### Three sharp discoveries in `apps/analytics/middleware.py`

1. **`response_ms` is always `0` (middleware return-order bug!):**
   Recall `config/settings/base.py:94-97`:
   - `RequestLoggingMiddleware` is **outer**.
   - `RequestAnalyticsMiddleware` is **inner**.
   On the way back out of the view, **inner finishes first**:
   1. `RequestAnalyticsMiddleware._record()` calls `getattr(request, "_duration_ms", 0)` -> `_duration_ms` does **not** exist yet -> returns **`0`**!
   2. `RequestLoggingMiddleware` runs *next* and sets `request._duration_ms = duration_ms` — too late!
   So real `RequestLog` rows written by middleware save `response_ms = 0`! *(Tests mask this because `_seed_logs()` in `tests/test_dashboard.py` passes `response_ms=50` directly!)*
2. **Redundant `/schema/`, `/docs/`, `/redoc/` check (line 32):**
   Line 28 already returns early if `not request.path.startswith("/api/v1/")`. Since OpenAPI lives at `/api/schema/`, `/api/docs/`, and `/api/redoc/` (not `/api/v1/...`), line 32 never matches in practice!
3. **`api_key` tracking via `request.auth` (unverified runtime caveat):**
   Line 50 checks `isinstance(getattr(request, "auth", None), APIKey)`. In DRF, `APIView.dispatch()` wraps Django's `HttpRequest` inside DRF's `Request`. DRF syncs `drf_request.user` back to the underlying `HttpRequest.user`, **whereas** `drf_request.auth` is commonly stored only on the DRF wrapper (`self._auth`)—not on Django's `HttpRequest`! Because DRF isn't installed locally here, we mark whether `request.auth` is present in Django middleware as **Unverified** at runtime (well worth testing with a real API-key request when Docker is running!).

## Do

1. Open `apps/analytics/models.py` and `apps/analytics/middleware.py`.
2. Re-check `config/settings/base.py` lines 94–97 side by side with `apps/common/middleware.py:74` and `apps/analytics/middleware.py:56` to verify the `_duration_ms` return-order bug yourself!

## Check

You should see with your own eyes:
- `config/settings/base.py:95` lists `RequestLoggingMiddleware` *above* line 96 (`RequestAnalyticsMiddleware`).
- `apps/common/middleware.py:74` sets `request._duration_ms = duration_ms` *after* `self.get_response(request)`.
- `apps/analytics/middleware.py:58` reads `getattr(request, "_duration_ms", 0)` *after* its own `self.get_response(request)`.
- Therefore, `RequestAnalyticsMiddleware` always reads `0`!

*(Predicted directly from inspected code — not executed locally without Django/Postgres.)*

## Line by line

### Piece 1 — `apps/analytics/models.py`

<!-- source: apps/analytics/models.py:10-69 -->
```python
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

- **Lines 17–29:** Uses `on_delete=models.SET_NULL` on `RequestLog` (preserving anonymous/historical traffic stats even if a user or API key is deleted), whereas `DailyUsage` uses `CASCADE` (user-specific rollup rows vanish if the user is deleted).
- **Lines 42–45:** Composite indexes `(user, created_at)` and `(api_key, created_at)` match the exact `WHERE user = ? AND created_at >= ?` dashboard queries.
- **Lines 64–67:** `uniq_daily_usage_per_user_per_day` guarantees the nightly rollup job can never create duplicate rows for the same `(user, date)`.

### Piece 2 — `apps/analytics/middleware.py`

<!-- source: apps/analytics/middleware.py:21-73 -->
```python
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

- **Lines 39–42:** Wraps `_record()` in `try/except Exception` so an analytics DB hiccup can never turn a successful user request into HTTP 500 ("fail open" for observability).
- **Line 26 vs view queries:** Because `_record()` runs *after* `self.get_response(request)`, a call to `GET /api/v1/dashboard/usage/summary/` queries `RequestLog` **before** that very `GET` request is inserted into `RequestLog`!
- **Lines 69–73:** Notice `except Exception: pass` silently swallows quota errors (not even logged!). Look also at the comment on lines 63–65 noting why quota enforcement isn't blocked here: the response is already built!

## If it didn't work

| You see | It means | Fix |
|---|---|---|
| Every real request in `analytics_request_log` shows `response_ms = 0` | `RequestAnalyticsMiddleware` reads `request._duration_ms` *before* `RequestLoggingMiddleware` sets it. | Measure `time.monotonic()` inside `RequestAnalyticsMiddleware` itself (or swap order carefully) in your own fork. |
| Calling `GET /api/v1/dashboard/usage/summary/` shows 10 requests right after seeding 10, not 11 | The middleware writes the `RequestLog` row *after* the view runs. | Refresh once more — the previous call appears on the *next* read! |
| `api_key_id` is `NULL` on `RequestLog` rows (Unverified locally) | DRF may store `request.auth` only on its wrapper `Request`, not on Django's `HttpRequest`. | Worth testing live once Docker runs; inspect `request.auth` inside `RequestAnalyticsMiddleware._record()`. |

## Quiz

1. Why is `response_ms` always saved as `0` by `RequestAnalyticsMiddleware` today?
2. Why does `RequestLog.user` use `on_delete=models.SET_NULL`, while `DailyUsage.user` uses `on_delete=models.CASCADE`?
3. If `record_request(user)` raises `QuotaExceeded` inside `RequestAnalyticsMiddleware._record()`, what HTTP status code does the caller actually receive?

---

**Previous:** [Part 6 Index](README.md) · **Next:** [6.2 · Aggregation selectors and daily rollups](02-aggregation-selectors-and-rollups.md)

<details><summary>Quiz answers</summary>

1. In `MIDDLEWARE`, `RequestLoggingMiddleware` wraps `RequestAnalyticsMiddleware`. On the return path after the view finishes, `RequestAnalyticsMiddleware` runs first and calls `getattr(request, "_duration_ms", 0)` before `RequestLoggingMiddleware` has set `request._duration_ms`.
2. `RequestLog` is an append-only audit/traffic history table, so preserving logs (with `user=None`) keeps system-wide historical traffic counts intact after account deletion. `DailyUsage` is a per-user summary rollup with a non-null `user` FK, so it cascades away with the user.
3. Whatever status the view originally returned (for example, `200 OK`)! Lines 67–72 catch and silently swallow `Exception`, because the response was already computed.

</details>
