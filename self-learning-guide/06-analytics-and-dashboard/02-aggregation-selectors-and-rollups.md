# 6.2 · Aggregation Selectors and Rollups

**Time:** 30 min · **Before this:** [6.1 · Request Logging Middleware and Models](01-request-logging-middleware-and-models.md) · **Part:** [Part 6](README.md)

**You will learn:**
- Why `_scope(qs, user)` must *not* be written as `qs.filter(user=user)` when `user=None`
- How `daily_chart` zero-fills missing days for smooth frontend charts
- Which queries actually hit `DailyUsage` vs `RequestLog` (**README-vs-code mismatch**)
- How `rollup_daily_usage` stays idempotent with `update_or_create`

## Read

`apps/analytics/selectors.py` powers both customer charts (passing `user=request.user`) and staff system-wide charts (passing `user=None`).

### Crucial ORM trap: `filter(user=None)` ≠ "all users"!

In SQL/Django, `RequestLog.objects.filter(user=None)` generates `WHERE user_id IS NULL`—which returns **anonymous traffic only**, NOT everyone's traffic! That is why `_scope` explicitly branches:

```python
return qs if user is None else qs.filter(user=user)
```

### Pen-and-paper walkthrough of `daily_chart(user, days=5)`

Suppose today is `2026-05-10`, and `RequestLog` only has data on `2026-05-07` (`3` requests, `1` error) and `2026-05-10` (`2` requests, `0` errors):
1. `start = 2026-05-10 - timedelta(days=4)` → `2026-05-06`.
2. Database returns only 2 rows: `{2026-05-07: (3, 1), 2026-05-10: (2, 0)}`.
3. Loop `i in range(5)` fills every gap with zeros:
   - `2026-05-06`: `{"count": 0, "errors": 0}`
   - `2026-05-07`: `{"count": 3, "errors": 1}`
   - `2026-05-08`: `{"count": 0, "errors": 0}`
   - `2026-05-09`: `{"count": 0, "errors": 0}`
   - `2026-05-10`: `{"count": 2, "errors": 0}`

That way line charts never skip empty days!

### README-vs-code mismatch & small date caveat

- `README.md` says: *"dashboard queries hit the rollup, not the raw logs"*. In the actual code:
  - `usage_summary` → reads **`RequestLog`** (raw!)
  - `daily_chart` → reads **`RequestLog`** (raw!)
  - `recent_requests` → reads **`RequestLog`** (raw!)
  - `monthly_chart` → reads **`DailyUsage`** (the rollup!)
- Notice `monthly_chart` line 89 uses `timedelta(days=31 * (months - 1))` as an approximate month subtraction (which can occasionally include an extra earlier month around February/30-day months—e.g., `today = 2026-03-01`, `months = 2`: `Mar 1 - 31 days = Jan 29` → `.replace(day=1)` gives `2026-01-01`, covering **3** calendar months: Jan, Feb, Mar!).

## Do

1. Read `apps/analytics/selectors.py` below (split into two pieces).
2. Check line 43 (`usage_summary`): what does `success_rate` return when a brand-new user has `total = 0` requests?
3. Check line 131 (`rollup_daily_usage`): why does it filter `user__isnull=False`?

## Check

- Brand-new user (`total = 0`) → returns `100.0` instead of crashing with `ZeroDivisionError`!
- `rollup_daily_usage` filters `user__isnull=False` because `DailyUsage.user` is a required non-null foreign key (`analytics/models.py:51-55`).

## Line by line

### Piece 1: `apps/analytics/selectors.py` (summary & charts)

<!-- source: apps/analytics/selectors.py:19-98 -->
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

- **Line 35** · Conditional aggregation (`Count("id", filter=Q(status_code__gte=400))`) computes total requests, error count, and average latency in **one** SQL query!
- **Line 58** · `TruncDate("created_at")` groups timestamps by UTC calendar day inside PostgreSQL.
- **Lines 90–98** · Notice `monthly_chart` does **not** zero-fill missing months (unlike `daily_chart`, which zero-fills missing days).

### Piece 2: `apps/analytics/selectors.py` (nightly rollup)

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

- **Lines 123–131** · Defaults to yesterday (`timezone.now().date() - timedelta(days=1)`), groups by `user_id`, and computes counts + averages in PostgreSQL.
- **Lines 134–144** · `update_or_create` makes retrying a failed or backfilled rollup completely safe.

## If it didn't work

| You see | It means | Fix |
| --- | --- | --- |
| `monthly_chart` returns `[]` even after making API calls today | `monthly_chart` reads `DailyUsage`, which is only populated when `rollup_daily_usage` runs (default: yesterday!). | Run/schedule the rollup task for today's date if testing locally. |
| System dashboard accidentally shows `0` requests after refactoring `_scope` to `filter(user=user)` | Passing `None` to `filter(user=...)` produces `WHERE user_id IS NULL`. | Always keep the explicit `if user is None` branch! |

## Quiz

1. Why does `_scope(qs, user)` check `if user is None` instead of writing `qs.filter(user=user)`?
2. Which selector functions in `apps/analytics/selectors.py` read `DailyUsage`, and which read `RequestLog`?
3. What makes `rollup_daily_usage()` safe to re-run twice for the same date?

---

**Previous:** [6.1 · Request Logging Middleware and Models](01-request-logging-middleware-and-models.md) · **Next:** [6.3 · Dashboard and Staff Endpoints](03-dashboard-and-staff-endpoints.md)

<details><summary>Quiz answers</summary>

1. In Django's ORM, `filter(user=None)` means `WHERE user_id IS NULL` (anonymous rows only), not "no filter / all users".
2. Only `monthly_chart()` reads `DailyUsage`. `usage_summary()`, `daily_chart()`, and `recent_requests()` all read the raw `RequestLog` table (despite `README.md` stating dashboard queries hit the rollup).
3. It uses `DailyUsage.objects.update_or_create(user_id=..., date=target_date, defaults=...)`, backed by the `uniq_daily_usage_per_user_per_day` constraint, so re-running updates the existing row instead of duplicating it.

</details>
