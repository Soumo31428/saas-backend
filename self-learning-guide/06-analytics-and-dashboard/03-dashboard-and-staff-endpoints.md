# 6.3 · Dashboard and Staff Endpoints

**Time:** 25 min · **Before this:** [6.2 · Aggregation Selectors and Rollups](02-aggregation-selectors-and-rollups.md) · **Part:** [Part 6](README.md)

**You will learn:**
- Why `apps/dashboard/` has **no** models or services—only composition views and OpenAPI serializers
- How `_parse_int_param` clamps query parameters safely against invalid or huge values
- Why the three staff-only endpoints are separate URLs instead of a `?scope=all` flag (and note `README.md` omits them!)

## Read

`apps/dashboard/` is a pure *composition layer*: it pulls together data from `users`, `subscriptions`, `api_keys`, and `analytics` so a frontend dashboard can populate cards and charts cleanly.

| Method & full path | Permission | Selector / data source | Clamped param |
| --- | --- | --- | --- |
| `GET /api/v1/dashboard/overview/` | `IsAuthenticated` | user + subscription + `usage_summary(user, 30)` + active key count | — |
| `GET /api/v1/dashboard/usage/summary/` | `IsAuthenticated` | `usage_summary(user, days)` | `days`: 1–90 (default 30) |
| `GET /api/v1/dashboard/usage/daily/` | `IsAuthenticated` | `daily_chart(user, days)` | `days`: 1–90 (default 30) |
| `GET /api/v1/dashboard/usage/monthly/` | `IsAuthenticated` | `monthly_chart(user, months)` | `months`: 1–12 (default 6) |
| `GET /api/v1/dashboard/requests/recent/` | `IsAuthenticated` | `recent_requests(user, limit)` | `limit`: 1–100 (default 20) |
| `GET /api/v1/dashboard/system/overview/` | `IsStaffOrAbove` | `usage_summary(None, 30)` + all active keys + total users | — |
| `GET /api/v1/dashboard/system/usage/daily/` | `IsStaffOrAbove` | `daily_chart(None, days)` | `days`: 1–90 (default 30) |
| `GET /api/v1/dashboard/system/usage/monthly/` | `IsStaffOrAbove` | `monthly_chart(None, months)` | `months`: 1–12 (default 6) |

Look at the awesome design note inside `apps/dashboard/views.py:118-123`! Rather than adding a risky `?scope=all` query parameter to customer views (where forgetting one `if` check could leak every customer's metrics!), staff endpoints live at their own URLs gated directly by `permission_classes = [IsStaffOrAbove]`.

*(Doc-vs-code note: `README.md`'s API tour lists only the 5 user-scoped dashboard endpoints and omits the 3 `/dashboard/system/...` endpoints!)*

## Do

1. Read `apps/dashboard/views.py` below (key pieces) and open `apps/dashboard/serializers.py` and `apps/dashboard/urls.py`.
2. Trace `_parse_int_param(value, default=30, min_v=1, max_v=90)` on these inputs:
   - `None` → `30`
   - `"abc"` → `30`
   - `"-5"` → `1`
   - `"9999"` → `90`
   - `"14"` → `14`

## Check

- Invalid or missing parameters fall back gracefully to `default` instead of crashing with `500 ValueError`.
- Out-of-range numbers clamp cleanly to `[min_v, max_v]`, protecting the database from requests like `?days=999999` or `?limit=1000000`.
- Remember: `OverviewSerializer` and friends in `apps/dashboard/serializers.py` are used for `@extend_schema` OpenAPI documentation; the views return the plain dicts directly through `success(data)`.

## Line by line

### Piece 1: `apps/dashboard/views.py` (user overview & helper)

<!-- source: apps/dashboard/views.py:34-61 -->
```python
def _parse_int_param(value, default: int, min_v: int, max_v: int) -> int:
    try:
        n = int(value) if value is not None else default
    except (TypeError, ValueError):
        return default
    return max(min_v, min(max_v, n))


class OverviewView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(
        responses=OverviewSerializer,
        tags=["Dashboard"],
        summary="Single-call overview: user, subscription, usage, key count",
    )
    def get(self, request: Request) -> Response:
        user = request.user
        sub = get_active_subscription(user)
        data = {
            "user_summary": UserSerializer(user).data,
            "subscription": SubscriptionSerializer(sub).data if sub else None,
            "usage": usage_summary(user, days=30),
            "api_keys_active": APIKey.objects.filter(
                user=user, revoked_at__isnull=True
            ).count(),
        }
        return success(data)
```

- **Lines 34–39** · Clean clamping idiom: `max(min_v, min(max_v, n))`.
- **Lines 53–60** · Aggregates four subsystems in one HTTP call so the frontend loads the main dashboard screen without firing four parallel requests.

### Piece 2: `apps/dashboard/views.py` (staff-only system endpoints)

<!-- source: apps/dashboard/views.py:120-170 -->
```python
# ─── Staff-only, system-wide ──────────────────────────────────────────────────
#
# The views above answer "how am I using the API". These answer "how is everyone
# using the API", by passing user=None to the same selectors. They are separate
# endpoints rather than a flag on the existing ones so that the wider scope is
# gated by its own permission class and cannot be reached by a query parameter.


class SystemOverviewView(APIView):
    permission_classes = [IsStaffOrAbove]

    @extend_schema(
        responses=SystemOverviewSerializer,
        tags=["Dashboard"],
        summary="System-wide usage totals (staff only)",
    )
    def get(self, request: Request) -> Response:
        data = {
            "usage": usage_summary(None, days=30),
            "api_keys_active": APIKey.objects.filter(revoked_at__isnull=True).count(),
            "users_total": get_user_model().objects.count(),
        }
        return success(data)


class SystemDailyChartView(APIView):
    permission_classes = [IsStaffOrAbove]

    @extend_schema(
        parameters=[OpenApiParameter("days", int, description="Window in days (1–90)")],
        responses=DailyChartPointSerializer(many=True),
        tags=["Dashboard"],
        summary="System-wide daily request counts (staff only)",
    )
    def get(self, request: Request) -> Response:
        days = _parse_int_param(request.query_params.get("days"), 30, 1, 90)
        return success(daily_chart(None, days=days))


class SystemMonthlyChartView(APIView):
    permission_classes = [IsStaffOrAbove]

    @extend_schema(
        parameters=[OpenApiParameter("months", int, description="Window in months (1–12)")],
        responses=MonthlyChartPointSerializer(many=True),
        tags=["Dashboard"],
        summary="System-wide monthly request totals (staff only)",
    )
    def get(self, request: Request) -> Response:
        months = _parse_int_param(request.query_params.get("months"), 6, 1, 12)
        return success(monthly_chart(None, months=months))
```

- **Lines 126–127** · Separate class with `permission_classes = [IsStaffOrAbove]`: customers get `403`, anonymous callers get `401`.
- **Lines 136–138** · Calls `usage_summary(None, days=30)` and omits the `user=` filter on `APIKey` to count all active keys system-wide.

## If it didn't work

| You see | It means | Fix |
| --- | --- | --- |
| `?days=abc` still returns 30 days of data instead of `400` | `_parse_int_param` intentionally falls back to `default` on `ValueError`. | Expected behavior—not a crash. |
| `403` on `/api/v1/dashboard/system/overview/` | Your user's `role` is `"customer"`. | Only `"staff"` or `"admin"` roles pass `IsStaffOrAbove`. |

## Quiz

1. Why did the author build separate `/system/...` endpoints instead of adding `?all=true` to `/dashboard/overview/`?
2. What does `_parse_int_param("500", 30, 1, 90)` return?
3. Why does `apps/dashboard/` not contain `models.py` or `services.py`?

---

**Previous:** [6.2 · Aggregation Selectors and Rollups](02-aggregation-selectors-and-rollups.md) · **Next:** [Part 7 · Async Ops, Testing, and Capstone](../07-async-ops-testing-and-capstone/README.md)

<details><summary>Quiz answers</summary>

1. Separating the endpoints lets DRF enforce `IsStaffOrAbove` directly on the view class, making it much harder for a query-parameter bug to accidentally leak system-wide metrics to regular customers.
2. `90` (`max(1, min(90, 500))`).
3. It is a read-only composition layer that reuses models and selectors from `users`, `subscriptions`, `api_keys`, and `analytics`.

</details>
