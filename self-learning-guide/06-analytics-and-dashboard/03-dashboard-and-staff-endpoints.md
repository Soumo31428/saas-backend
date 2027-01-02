# 6.3 · Dashboard and Staff Endpoints

**Time:** 30 minutes · **Before this:** [6.2 · Aggregation selectors and daily rollups](02-aggregation-selectors-and-rollups.md) · **Part:** [Part 6](README.md)

**You will learn:**
- How `apps/dashboard/` composes data from four other apps without owning any DB models.
- All 8 dashboard routes: 5 customer-scoped + 3 undocumented staff-only `/system/` routes.
- Why staff endpoints are separate URLs gated by `IsStaffOrAbove` rather than a `?scope=all` query parameter.
- How `_parse_int_param()` safely clamps bad query params.

## Read

Think of `apps/dashboard/` as the **executive report folder**: it owns no filing cabinets (no `models.py`, no migrations), and simply gathers summaries from `users`, `subscriptions`, `api_keys`, and `analytics`.

### All 8 endpoints (`apps/dashboard/urls.py`)

| Method | Full URL | Permission | Selector / query | Query param (default, min–max) |
|---|---|---|---|---|
| `GET` | `/api/v1/dashboard/overview/` | `IsAuthenticated` | User + active sub + `usage_summary(user, 30)` + active API key count | — |
| `GET` | `/api/v1/dashboard/usage/summary/` | `IsAuthenticated` | `usage_summary(user, days)` | `days` (30, 1–90) |
| `GET` | `/api/v1/dashboard/usage/daily/` | `IsAuthenticated` | `daily_chart(user, days)` | `days` (30, 1–90) |
| `GET` | `/api/v1/dashboard/usage/monthly/` | `IsAuthenticated` | `monthly_chart(user, months)` | `months` (6, 1–12) |
| `GET` | `/api/v1/dashboard/requests/recent/` | `IsAuthenticated` | `recent_requests(user, limit)` | `limit` (20, 1–100) |
| `GET` | `/api/v1/dashboard/system/overview/` | `IsStaffOrAbove` | `usage_summary(None, 30)` + all active keys + total users | — |
| `GET` | `/api/v1/dashboard/system/usage/daily/` | `IsStaffOrAbove` | `daily_chart(None, days)` | `days` (30, 1–90) |
| `GET` | `/api/v1/dashboard/system/usage/monthly/` | `IsStaffOrAbove` | `monthly_chart(None, months)` | `months` (6, 1–12) |

*(Reminder: the last three `/system/` endpoints are **not** listed in `README.md`!)*

### Smart security design choice

Instead of adding `?all=true` to `/dashboard/usage/summary/` (where one forgotten `if request.user.role == "admin":` check leaks everyone's data!), this repo puts system-wide analytics on **dedicated URLs** (`/system/...`) protected by `permission_classes = [IsStaffOrAbove]`.

## Do

1. Open `apps/dashboard/urls.py`, `apps/dashboard/serializers.py`, and `apps/dashboard/views.py`.
2. Notice `apps/dashboard/serializers.py` defines response schemas purely for **OpenAPI documentation** (`@extend_schema(responses=...)`)—the views pass selector dicts straight into `success(...)`!
3. Trace `_parse_int_param()` on four inputs: `None`, `"abc"`, `"-5"`, and `"9999"` with `(default=30, min_v=1, max_v=90)`.

## Check

Predicted from `_parse_int_param()`:
- `None` -> `30`
- `"abc"` -> `30` (`ValueError` caught cleanly — no 500!)
- `"-5"` -> `1` (clamped to `min_v`)
- `"9999"` -> `90` (clamped to `max_v`)

## Line by line

### Piece 1 — `_parse_int_param` and `OverviewView`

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

- **Line 39:** Classic Python clamping idiom `max(min_v, min(max_v, n))` prevents callers from requesting `?days=100000` (huge DB scan) or `?days=-1` (nonsense date window).
- **Lines 53–60:** Bundles 4 dashboard widgets into one HTTP round-trip so the frontend loads fast with a single request instead of four. Notice `subscription` returns `None` cleanly if a user somehow has no active subscription (no 404 crash!).

### Piece 2 — Staff-only system views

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

- **Lines 123–126:** Notice the author's clear design rationale right in the comment! Separate endpoints + explicit permission class = much harder to accidentally expose across tenants.
- **Line 141:** Calls `get_user_model()` instead of importing `User` directly—good Django habit so `dashboard` stays decoupled from `AUTH_USER_MODEL`.

### Piece 3 — `apps/dashboard/serializers.py` (docs-only serializers)

<!-- source: apps/dashboard/serializers.py:1-47 -->
```python
"""Dashboard response serializers — documented in OpenAPI."""
from __future__ import annotations

from rest_framework import serializers


class UsageSummarySerializer(serializers.Serializer):
    window_days = serializers.IntegerField()
    total_requests = serializers.IntegerField()
    error_requests = serializers.IntegerField()
    success_rate = serializers.FloatField()
    avg_response_ms = serializers.IntegerField()


class DailyChartPointSerializer(serializers.Serializer):
    date = serializers.DateField()
    count = serializers.IntegerField()
    errors = serializers.IntegerField()


class MonthlyChartPointSerializer(serializers.Serializer):
    month = serializers.CharField()
    count = serializers.IntegerField()
    errors = serializers.IntegerField()


class RecentRequestSerializer(serializers.Serializer):
    method = serializers.CharField()
    path = serializers.CharField()
    status_code = serializers.IntegerField()
    response_ms = serializers.IntegerField()
    created_at = serializers.DateTimeField()


class OverviewSerializer(serializers.Serializer):
    user_summary = serializers.DictField()
    subscription = serializers.DictField(allow_null=True)
    usage = UsageSummarySerializer()
    api_keys_active = serializers.IntegerField()


class SystemOverviewSerializer(serializers.Serializer):
    """System-wide totals for the staff dashboard."""

    usage = UsageSummarySerializer()
    api_keys_active = serializers.IntegerField()
    users_total = serializers.IntegerField()
```

- **Lines 7–47:** None of these classes are instantiated in `views.py`. They exist purely so `@extend_schema(responses=...)` tells Swagger and Redoc what keys each selector returns (including `RecentRequestSerializer` for `/requests/recent/`).

## If it didn't work

| You see | It means | Fix |
|---|---|---|
| `?days=abc` silently returns 30 days of data instead of `400` | `_parse_int_param()` catches `ValueError` and returns `default`. | Expected design choice for forgiving chart queries. |
| Customer JWT gets `403` on `/api/v1/dashboard/system/overview/` | `IsStaffOrAbove` blocks `"customer"` role. | Expected! Only `"staff"` or `"admin"` roles can call `/system/*`. |
| Swagger shows `OverviewSerializer`, yet code doesn't instantiate it | Serializers in `apps/dashboard/serializers.py` are used only by `@extend_schema(...)` to document response shapes. | If you change a selector's dict keys, remember to update the matching serializer so OpenAPI stays accurate! |

## Quiz

1. Why did the author create three separate `/system/` views instead of adding `?scope=system` to the existing dashboard views?
2. What does `_parse_int_param("999", 30, 1, 90)` return? What does `_parse_int_param("not-a-number", 30, 1, 90)` return?
3. If someone adds a new field `"p95_ms"` to `usage_summary()` in `apps/analytics/selectors.py`, what file in `apps/dashboard/` must they update so Swagger/Redoc stays accurate?

---

**Previous:** [6.2 · Aggregation selectors and daily rollups](02-aggregation-selectors-and-rollups.md) · **Next:** [Part 7 · Background Jobs, Production, Testing & Capstone](../07-async-ops-testing-and-capstone/README.md)

<details><summary>Quiz answers</summary>

1. Separate URLs let DRF enforce `permission_classes = [IsStaffOrAbove]` declaratively on the entire class, preventing privilege-escalation bugs where a query-parameter flag accidentally bypasses role checks.
2. `"999"` returns `90` (clamped to `max_v`); `"not-a-number"` returns `30` (`default`).
3. `apps/dashboard/serializers.py` (`UsageSummarySerializer`), because the views return the selector dicts directly while `@extend_schema` uses the serializer to generate the OpenAPI contract.

</details>
