# 6.2 · Aggregation Selectors and Daily Rollups

**Time:** 30 minutes · **Before this:** [6.1 · Request logging middleware and models](01-request-logging-middleware-and-models.md) · **Part:** [Part 6](README.md)

**You will learn:**
- Why `_scope(qs, user)` explicitly checks `if user is None` instead of passing `user=None` to `.filter()`.
- How `usage_summary()`, `daily_chart()`, `monthly_chart()`, `recent_requests()`, and `rollup_daily_usage()` work.
- Why `daily_chart()` zero-fills missing dates, and where `README.md` exaggerates `DailyUsage` usage.

## Read

Here are all five functions in `apps/analytics/selectors.py`:

| Function | Table queried | Supports `user=None` (staff system-wide)? | What it returns |
|---|---|---|---|
| `usage_summary(user, days=30)` | `RequestLog` | Yes | Dict with `window_days`, `total_requests`, `error_requests`, `success_rate`, `avg_response_ms` |
| `daily_chart(user, days=30)` | `RequestLog` | Yes | List of `days` dicts (`date`, `count`, `errors`), **zero-filled** for quiet days |
| `monthly_chart(user, months=6)` | **`DailyUsage`** | Yes | List of `{month: "YYYY-MM", count, errors}` sorted by month (NOT zero-filled!) |
| `recent_requests(user, limit=20)` | `RequestLog` | No (always scoped to `user`) | Latest `limit` requests |
| `rollup_daily_usage(target_date=None)` | Reads `RequestLog`, writes `DailyUsage` | Aggregates all non-null users | Number of `(user, date)` rows created/updated |

### README vs actual code

`README.md` line 32 says: *"dashboard queries hit the rollup, not the raw logs."* In the actual code above, **only `monthly_chart()` reads `DailyUsage`!** The other three read `RequestLog` directly so recent stats appear live before the nightly rollup runs.

### Hand-worked example: `daily_chart(user, days=4)`

Suppose today is `2026-05-10`, so `start = 2026-05-10 - 3 days = 2026-05-07`.
Suppose `RequestLog` has 3 rows on `2026-05-08` (1 with status 500) and 2 rows on `2026-05-10` (0 errors).
- `by_day` = `{2026-05-08: {"day": ..., "count": 3, "errors": 1}, 2026-05-10: {"day": ..., "count": 2, "errors": 0}}`
- The loop `for i in range(4):` fills `2026-05-07` and `2026-05-09` with `count: 0, errors: 0` so a frontend line chart gets an evenly spaced 4-point x-axis!

## Do

1. Open `apps/analytics/selectors.py` (145 lines) and trace `_scope()` through `usage_summary()`, `daily_chart()`, `monthly_chart()`, and `rollup_daily_usage()`.
2. Spot one tiny math detail in `monthly_chart()` line 90: `timedelta(days=31 * (months - 1))` can step slightly into an extra month across shorter months like February (e.g., `months=6` could return up to 7 month buckets when `31 * 5 = 155` days crosses into an earlier month!).

## Check

Verify from `apps/analytics/selectors.py`:
- When `total == 0`, `usage_summary()` avoids division-by-zero (`ZeroDivisionError`) and returns `success_rate: 100.0`.
- `error_count` / `errors` counts HTTP status codes `>= 400` (both `4xx` client errors and `5xx` server errors).
- `rollup_daily_usage()` defaults `target_date` to **yesterday** (`timezone.now().date() - timedelta(days=1)`) and filters `user__isnull=False` so anonymous logs don't crash `DailyUsage`'s non-null `user` FK.

## Line by line

### Piece 1 — `_scope` and `usage_summary`

<!-- source: apps/analytics/selectors.py:19-46 -->
```python
def _scope(qs, user):
    """Limit a queryset to one user, or leave it system-wide when user is None.

    This cannot be expressed as `filter(user=user)`: passing None there means
    "user IS NULL" — anonymous traffic only — rather than "every user". The
    distinction has to be explicit.
    """
    return qs if user is None else qs.filter(user=user)


def usage_summary(user, days: int = 30) -> dict[str, Any]:
    """High-level summary card data. `user=None` aggregates across all users."""
    since = timezone.now() - timedelta(days=days)
    qs = _scope(RequestLog.objects.filter(created_at__gte=since), user)
    aggregates = qs.aggregate(
        total=Count("id"),
        errors=Count("id", filter=Q(status_code__gte=400)),
        avg_ms=Avg("response_ms"),
    )
    total = aggregates["total"] or 0
    errors = aggregates["errors"] or 0
    return {
        "window_days": days,
        "total_requests": total,
        "error_requests": errors,
        "success_rate": round(((total - errors) / total) * 100, 2) if total else 100.0,
        "avg_response_ms": int(aggregates["avg_ms"] or 0),
    }
```

- **Lines 19–26:** Classic Django ORM bug prevented cleanly! Calling `.filter(user=None)` generates `WHERE user_id IS NULL` (only anonymous rows), **not** "all rows". `_scope` makes the distinction explicit and impossible to miss.
- **Line 35:** Conditional aggregation (`Count("id", filter=Q(status_code__gte=400))`) computes total count, error count, and average latency in **one** SQL query instead of three!
- **Line 44:** `if total else 100.0` prevents `ZeroDivisionError` for brand-new users with zero traffic.

### Piece 2 — `daily_chart` and `monthly_chart`

<!-- source: apps/analytics/selectors.py:49-98 -->
```python
def daily_chart(user, days: int = 30) -> list[dict[str, Any]]:
    """Daily request counts for chart consumption.

    Reads from `RequestLog` for the trailing window. For longer windows or
    higher scale, switch to `DailyUsage`. `user=None` aggregates across all users.
    """
    today = timezone.now().date()
    start = today - timedelta(days=days - 1)
    qs = (
        _scope(RequestLog.objects.filter(created_at__date__gte=start), user)
        .annotate(day=TruncDate("created_at"))
        .values("day")
        .annotate(
            count=Count("id"),
            errors=Count("id", filter=Q(status_code__gte=400)),
        )
        .order_by("day")
    )
    by_day = {row["day"]: row for row in qs}

    # Fill missing days with zeros for clean charting
    out: list[dict[str, Any]] = []
    for i in range(days):
        day = start + timedelta(days=i)
        row = by_day.get(day, {"count": 0, "errors": 0})
        out.append(
            {
                "date": day.isoformat(),
                "count": row["count"],
                "errors": row["errors"],
            }
        )
    return out


def monthly_chart(user, months: int = 6) -> list[dict[str, Any]]:
    """Monthly aggregates from the DailyUsage rollup.

    `user=None` aggregates across all users.
    """
    today = timezone.now().date().replace(day=1)
    earliest = (today.replace(day=1) - timedelta(days=31 * (months - 1))).replace(day=1)
    qs = _scope(DailyUsage.objects.filter(date__gte=earliest), user)
    buckets: dict[str, dict[str, int]] = {}
    for row in qs:
        key = row.date.strftime("%Y-%m")
        b = buckets.setdefault(key, {"count": 0, "errors": 0})
        b["count"] += row.request_count
        b["errors"] += row.error_count
    return [{"month": k, **v} for k, v in sorted(buckets.items())]
```

- **Lines 58–66:** `TruncDate("created_at")` + `.values("day").annotate(...)` generates SQL `GROUP BY DATE(created_at)`—fast aggregation inside PostgreSQL instead of loading thousands of rows into Python!
- **Lines 70–79:** Guarantees `len(out) == days` with ISO `"YYYY-MM-DD"` dates.
- **Lines 89–95:** Uses Python `dict.setdefault(...)` to roll daily rows into `"YYYY-MM"` buckets in memory (small table!). Note `monthly_chart` only includes months that have `DailyUsage` rows—unlike `daily_chart`, it does not zero-fill empty months.

### Piece 3 — `rollup_daily_usage`

<!-- source: apps/analytics/selectors.py:118-145 -->
```python
def rollup_daily_usage(target_date: date | None = None) -> int:
    """Compute DailyUsage rows for `target_date` (default: yesterday).

    Idempotent: uses update_or_create keyed on (user, date).
    """
    target_date = target_date or (timezone.now().date() - timedelta(days=1))
    qs = (
        RequestLog.objects.filter(created_at__date=target_date, user__isnull=False)
        .values("user_id")
        .annotate(
            request_count=Count("id"),
            error_count=Count("id", filter=Q(status_code__gte=400)),
            avg_ms=Avg("response_ms"),
        )
    )
    count = 0
    for row in qs:
        DailyUsage.objects.update_or_create(
            user_id=row["user_id"],
            date=target_date,
            defaults={
                "request_count": row["request_count"],
                "error_count": row["error_count"],
                "avg_response_ms": int(row["avg_ms"] or 0),
            },
        )
        count += 1
    return count
```

- **Lines 133–141:** **Idempotent!** If Celery Beat accidentally runs yesterday's rollup twice (or an engineer re-runs it manually to backfill), `update_or_create` cleanly overwrites the existing `(user_id, target_date)` row instead of doubling counts or crashing on `uniq_daily_usage_per_user_per_day`!

## If it didn't work

| You see | It means | Fix |
|---|---|---|
| `GET /dashboard/usage/monthly/` returns `[]` even after making API calls today | `monthly_chart()` reads `DailyUsage`, which is only populated when `rollup_daily_usage` runs (default: yesterday). | Run the rollup task in Celery/shell (or configure Beat in `/admin/` — see Part 7.1). |
| Staff dashboard shows 0 users' traffic when calling `filter(user=None)` in a custom selector | Django interprets `user=None` as `WHERE user_id IS NULL`. | Always reuse `_scope(qs, user)`. |
| `daily_chart` shows fewer requests than expected right around midnight UTC | `TIME_ZONE = "UTC"` in `config/settings/base.py:175`. | Remember all dates/rollups group in UTC, not your local timezone. |

## Quiz

1. Why would replacing `_scope(qs, user)` with `qs.filter(user=user)` silently break all three staff `/dashboard/system/` endpoints?
2. Why is `rollup_daily_usage()` safe to run twice for the same date?
3. Which dashboard selector actually queries `DailyUsage` instead of raw `RequestLog`?

---

**Previous:** [6.1 · Request logging middleware and models](01-request-logging-middleware-and-models.md) · **Next:** [6.3 · Dashboard and staff endpoints](03-dashboard-and-staff-endpoints.md)

<details><summary>Quiz answers</summary>

1. Passing `user=None` to Django's `.filter(user=None)` translates to SQL `WHERE user_id IS NULL` (anonymous traffic only), NOT "no filter / all users".
2. It calls `DailyUsage.objects.update_or_create(user_id=..., date=target_date, defaults=...)`, updating the single row matching the `(user, date)` unique constraint rather than inserting a duplicate or adding onto the old count.
3. Only `monthly_chart()`. `usage_summary()`, `daily_chart()`, and `recent_requests()` still read `RequestLog` directly.

</details>
