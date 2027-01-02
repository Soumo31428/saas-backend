# 5.2 · Subscription Services, Middleware, and API

**Time:** 35 minutes · **Before this:** [5.1 · Plans, subscriptions, and usage quotas](01-plans-subscriptions-and-quotas.md) · **Part:** [Part 5](README.md)

**You will learn:**
- How `subscribe()`, `cancel()`, `record_request()`, and `expire_due_subscriptions()` transition state atomically.
- Why `F("requests_used") + 1` avoids lost updates under concurrent requests (and the tiny check-then-increment race window left).
- All four `/api/v1/subscriptions/` endpoints, `SubscriptionContextMiddleware`, and `HasFeature.with_key()`.

## Read

> **How this repo uses services & selectors**
> - *Services (`services.py`)* own every state change (`subscribe`, `cancel`, `record_request`, `expire_due_subscriptions`) wrapped in `@transaction.atomic` where needed.
> - *Selectors (`selectors.py`)* own reusable reads (`get_active_subscription`, `get_current_quota`, `get_plan_by_slug`) so views, middleware, and services never copy-paste the same ORM filters.
> - *Helper note:* `has_feature(user, feature_key)` at `apps/subscriptions/services.py:178` offers a clean Python feature check for services/tasks, while `HasFeature.with_key(...)` offers the DRF permission version for views.

### API endpoints (`apps/subscriptions/urls.py`)

| Method | Full URL | View | Auth? | Action |
|---|---|---|---|---|
| `GET` | `/api/v1/subscriptions/plans/` | `PlanListView` | Public (`permission_classes = []`, `authentication_classes = []`) | Lists active plans ordered by price |
| `GET` | `/api/v1/subscriptions/me/` | `MySubscriptionView` | `IsAuthenticated` | Returns current active subscription + `current_quota` |
| `POST` | `/api/v1/subscriptions/subscribe/` | `SubscribeView` | `IsAuthenticated` | Subscribe, upgrade, or downgrade (`{"plan_slug": "..."}`); no payment gateway yet |
| `POST` | `/api/v1/subscriptions/cancel/` | `CancelSubscriptionView` | `IsAuthenticated` | Cancels active sub and immediately re-enrolls in `Free` |

### Four real-world subtleties in `apps/subscriptions/`

1. **`SubscriptionContextMiddleware` runs before DRF auth:** Because `JWTAuthentication` and `APIKeyAuthentication` run lazily inside DRF views, `request.user` is `AnonymousUser` inside Django middleware for Bearer/API-key requests! Thus `request.subscription` is `None` and `request.subscription_plan_slug` stays `"free"` for JWT/API-key requests—affecting `PlanScopedUserThrottle`, `HasActiveSubscription`, and `HasFeature` (none of the built-in views attach `HasActiveSubscription`/`HasFeature` today, though custom views would notice immediately!).
2. **`HasFeature` docstring vs code:** Line 20 of `permissions.py` says `permission_classes = [HasFeature('api_keys')]`, while lines 22–23 show the actual API: `permission_classes = [HasFeature.with_key("api_keys")]` (because DRF expects permission **classes**, not instances, in `permission_classes`).
3. **Feb 29 leap-day edge case on Free plans:** Line 102 of `services.py` computes `start.replace(year=start.year + 50)`. If a user signs up on February 29 (e.g., 2028-02-29), year `2078` is not a leap year and Python raises `ValueError: day is out of range for month`! (Using `timedelta(days=365 * 50)` or `relativedelta` avoids it.)
4. **Quota check-then-increment & `cancel()` on Free:**
   - `record_request()` reads `quota.requests_used`, checks `>= limit`, and *then* runs `F("requests_used") + 1`. The increment itself won't lose counts, yet two concurrent requests at `999/1000` can both pass the Python `if` check and push usage to `1001`.
   - Calling `POST /subscriptions/cancel/` when already on `Free` cancels the `Free` subscription and enrolls a brand-new `Free` subscription (resetting `requests_used` to `0`!).

## Do

1. Open `apps/subscriptions/selectors.py`, `apps/subscriptions/services.py`, `apps/subscriptions/permissions.py`, `apps/subscriptions/middleware.py`, `apps/subscriptions/serializers.py`, and `apps/subscriptions/views.py`.
2. Notice `apps/subscriptions/services.py` does **not** touch Stripe or any payment processor—`subscribe()` immediately switches the plan in PostgreSQL (ready for billing webhook integration later).

## Check

Verify in the files you opened:
- `subscribe()` cancels `current` **before** calling `_create_subscription()` so `uniq_active_subscription_per_user` stays satisfied.
- `expire_due_subscriptions()` wraps each user in its own `with transaction.atomic():` and `try/except`, so one broken row doesn't roll back the whole nightly sweep!
- `SubscriptionSerializer.get_current_quota()` returns `None` if no quota row covers `now`, otherwise serialized `UsageQuota`.

## Line by line

### Piece 1 — `apps/subscriptions/services.py` (subscribe, cancel, `_create_subscription`)

<!-- source: apps/subscriptions/services.py:41-104 -->
```python
@transaction.atomic
def subscribe(*, user, plan_slug: str) -> Subscription:
    """Subscribe a user to a plan, replacing any existing active subscription."""
    plan = get_plan_by_slug(plan_slug)
    if not plan:
        raise NotFound("Plan not found.", code="plan_not_found")

    current = get_active_subscription(user)
    if current and current.plan_id == plan.id:
        raise Conflict("Already subscribed to this plan.", code="already_subscribed")

    # Mark the existing subscription as canceled before creating a new one
    if current:
        current.status = SubscriptionStatus.CANCELED
        current.canceled_at = timezone.now()
        current.save(update_fields=["status", "canceled_at", "updated_at"])

    return _create_subscription(
        user=user,
        plan=plan,
        expires=plan.duration_days > 0,
    )


def upgrade(*, user, plan_slug: str) -> Subscription:
    """Alias for subscribe; semantically clearer in API."""
    return subscribe(user=user, plan_slug=plan_slug)


def downgrade(*, user, plan_slug: str = PlanSlug.FREE) -> Subscription:
    return subscribe(user=user, plan_slug=plan_slug)


@transaction.atomic
def cancel(*, user) -> Subscription:
    """Cancel the user's active subscription (immediate)."""
    sub = get_active_subscription(user)
    if not sub:
        raise NotFound("No active subscription to cancel.", code="no_active_subscription")
    sub.status = SubscriptionStatus.CANCELED
    sub.canceled_at = timezone.now()
    sub.auto_renew = False
    sub.save(update_fields=["status", "canceled_at", "auto_renew", "updated_at"])
    # Re-enroll in Free so the user keeps a baseline plan
    return enroll_in_free_plan(user)


def _create_subscription(*, user, plan: Plan, expires: bool) -> Subscription:
    """Internal: actually create the Subscription + opening UsageQuota."""
    start, end = default_period_window(plan)
    sub = Subscription.objects.create(
        user=user,
        plan=plan,
        status=SubscriptionStatus.ACTIVE,
        started_at=start,
        expires_at=end if expires else None,
        auto_renew=expires,
    )
    UsageQuota.objects.create(
        subscription=sub,
        period_start=start,
        period_end=end if expires else start.replace(year=start.year + 50),
    )
    return sub
```

- **Lines 48–49:** Rejects subscribing to your *current* plan with `409 Conflict` (`already_subscribed`).
- **Lines 52–56:** Saves `CANCELED` first inside the transaction, freeing the partial unique slot before line 58 inserts the new `ACTIVE` row.
- **Lines 96–97:** Paid plans (`duration_days > 0`) get `expires_at=end` and `auto_renew=True`. Free plan (`duration_days == 0`) gets `expires_at=None` and `auto_renew=False`.
- **Line 102:** Sets `period_end` 50 years out for Free (remember the Feb 29 leap-day edge case!). Note this also means Free users' `1,000` request quota doesn't automatically reset monthly—it spans 50 years unless rotated or canceled!

### Piece 2 — `apps/subscriptions/services.py` (atomic usage + expiry sweep)

<!-- source: apps/subscriptions/services.py:110-172 -->
```python
def record_request(user) -> None:
    """Increment the current period's usage counter atomically.

    Raises QuotaExceeded if the user is over their plan's request_quota.
    """
    sub = get_active_subscription(user)
    if not sub:
        # No subscription means no quota; users without a sub shouldn't reach
        # billed endpoints. Auto-enroll free as a safety net.
        sub = enroll_in_free_plan(user)

    quota = _current_or_rotate_quota(sub)
    limit = sub.plan.request_quota

    if limit and quota.requests_used >= limit:
        raise QuotaExceeded(
            f"Monthly quota of {limit} requests exceeded for plan '{sub.plan.slug}'.",
            code="quota_exceeded",
            details={"plan": sub.plan.slug, "limit": limit, "used": quota.requests_used},
        )

    # Atomic increment to survive concurrent requests
    UsageQuota.objects.filter(pk=quota.pk).update(
        requests_used=models.F("requests_used") + 1
    )


def _current_or_rotate_quota(sub: Subscription) -> UsageQuota:
    """Return the current period's quota, rotating to a new period if needed."""
    quota = get_current_quota(sub)
    if quota:
        return quota
    start, end = default_period_window(sub.plan)
    return UsageQuota.objects.create(
        subscription=sub, period_start=start, period_end=end
    )


# ---------------------------------------------------------------------------
# Expiry sweep (called by Celery beat)
# ---------------------------------------------------------------------------
def expire_due_subscriptions() -> int:
    """Mark active subscriptions whose `expires_at` has passed as expired.

    Returns the number affected. Idempotent.
    """
    now = timezone.now()
    qs = Subscription.objects.filter(
        status=SubscriptionStatus.ACTIVE,
        expires_at__lte=now,
        expires_at__isnull=False,
    )
    affected = 0
    for sub in qs.select_related("user", "plan"):
        try:
            with transaction.atomic():
                sub.status = SubscriptionStatus.EXPIRED
                sub.save(update_fields=["status", "updated_at"])
                enroll_in_free_plan(sub.user)
                affected += 1
        except Exception:  # pragma: no cover
            logger.exception("Failed to expire subscription %s", sub.id)
    return affected
```

- **Lines 132–134:** `models.F("requests_used") + 1` sends `UPDATE subscriptions_usage_quota SET requests_used = requests_used + 1 WHERE id = ...` directly to PostgreSQL! Compare that with Python `quota.requests_used += 1; quota.save()`, which loses updates when two requests read `10` at the same time and both write `11`.
- **Lines 157–161:** Note `expires_at__isnull=False` skips Free perpetual plans cleanly.
- **Line 165:** Per-row `transaction.atomic()` isolates failures: expiring user #1 succeeds even if user #2 hits an unexpected error.

<!-- source: apps/subscriptions/services.py:175-182 -->
```python
# ---------------------------------------------------------------------------
# Feature gates
# ---------------------------------------------------------------------------
def has_feature(user, feature_key: str) -> bool:
    sub = get_active_subscription(user)
    if not sub:
        return False
    return bool(sub.plan.features.get(feature_key))
```

- **Lines 178–182:** Returns `True`/`False` straight from the database (`sub.plan.features`), unlike `HasFeature` which depends on `request.subscription` from middleware. (Not wired into views yet, ready for service-layer feature checks — note it also checks `status="active"` via `get_active_subscription` rather than `sub.is_active`!)

### Piece 3 — `selectors.py`, `serializers.py`, and `views.py`

<!-- source: apps/subscriptions/selectors.py:1-31 -->
```python
"""Read-side queries for subscriptions."""
from __future__ import annotations

from django.utils import timezone

from .models import Plan, Subscription, SubscriptionStatus, UsageQuota


def get_active_subscription(user) -> Subscription | None:
    return (
        Subscription.objects.select_related("plan")
        .filter(user=user, status=SubscriptionStatus.ACTIVE)
        .first()
    )


def get_current_quota(subscription: Subscription) -> UsageQuota | None:
    now = timezone.now()
    return (
        UsageQuota.objects.filter(
            subscription=subscription,
            period_start__lte=now,
            period_end__gt=now,
        )
        .order_by("-period_start")
        .first()
    )


def get_plan_by_slug(slug: str) -> Plan | None:
    return Plan.objects.filter(slug=slug, is_active=True).first()
```

- **Line 11:** `select_related("plan")` fetches the `Subscription` and its `Plan` in a single SQL `JOIN`.
- **Lines 22–23:** Half-open window `period_start <= now < period_end` ensures back-to-back billing periods never overlap at the exact boundary second.

<!-- source: apps/subscriptions/serializers.py:9-71 -->
```python
class PlanSerializer(serializers.ModelSerializer):
    class Meta:
        model = Plan
        fields = (
            "id",
            "name",
            "slug",
            "description",
            "price",
            "currency",
            "request_quota",
            "rate_limit_per_minute",
            "max_api_keys",
            "duration_days",
            "features",
            "is_active",
        )
        read_only_fields = fields


class SubscribeSerializer(serializers.Serializer):
    plan_slug = serializers.SlugField()


class UsageQuotaSerializer(serializers.ModelSerializer):
    quota_remaining = serializers.IntegerField(read_only=True)

    class Meta:
        model = UsageQuota
        fields = (
            "id",
            "period_start",
            "period_end",
            "requests_used",
            "quota_remaining",
        )
        read_only_fields = fields


class SubscriptionSerializer(serializers.ModelSerializer):
    plan = PlanSerializer(read_only=True)
    current_quota = serializers.SerializerMethodField()

    class Meta:
        model = Subscription
        fields = (
            "id",
            "plan",
            "status",
            "started_at",
            "expires_at",
            "canceled_at",
            "auto_renew",
            "current_quota",
            "created_at",
        )
        read_only_fields = fields

    def get_current_quota(self, obj: Subscription) -> dict | None:
        from .selectors import get_current_quota

        q = get_current_quota(obj)
        return UsageQuotaSerializer(q).data if q else None
```

- **Lines 9–71:** Textbook example of this repo's serializer style! `PlanSerializer`, `UsageQuotaSerializer`, and `SubscriptionSerializer` are read-only `ModelSerializer`s, while `SubscribeSerializer` is a 1-field input-only `serializers.Serializer`.

<!-- source: apps/subscriptions/views.py:19-79 -->
```python
class PlanListView(APIView):
    """Public list of subscribable plans."""

    permission_classes: list = []
    authentication_classes: list = []

    @extend_schema(
        responses=PlanSerializer(many=True),
        tags=["Subscriptions"],
        summary="List available plans",
    )
    def get(self, request: Request) -> Response:
        plans = Plan.objects.filter(is_active=True).order_by("price")
        return success(PlanSerializer(plans, many=True).data)


class MySubscriptionView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(
        responses=SubscriptionSerializer,
        tags=["Subscriptions"],
        summary="Get my current subscription",
    )
    def get(self, request: Request) -> Response:
        sub = get_active_subscription(request.user)
        if not sub:
            raise NotFound("No active subscription.", code="no_active_subscription")
        return success(SubscriptionSerializer(sub).data)


class SubscribeView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(
        request=SubscribeSerializer,
        responses=SubscriptionSerializer,
        tags=["Subscriptions"],
        summary="Subscribe / upgrade / downgrade to a plan",
    )
    def post(self, request: Request) -> Response:
        serializer = SubscribeSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        sub = services.subscribe(
            user=request.user,
            plan_slug=serializer.validated_data["plan_slug"],
        )
        return success(SubscriptionSerializer(sub).data, "Subscription updated.")


class CancelSubscriptionView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(
        responses=SubscriptionSerializer,
        tags=["Subscriptions"],
        summary="Cancel active subscription (downgrades to Free)",
    )
    def post(self, request: Request) -> Response:
        sub = services.cancel(user=request.user)
        return success(SubscriptionSerializer(sub).data, "Subscription canceled.")
```

- **Lines 22–23:** Clearing *both* `permission_classes` and `authentication_classes` keeps `/plans/` fast and public even if a client sends an expired Bearer token!

### Piece 4 — `middleware.py` & `permissions.py`

<!-- source: apps/subscriptions/middleware.py:16-33 -->
```python
class SubscriptionContextMiddleware:
    def __init__(self, get_response: Callable[[HttpRequest], HttpResponse]) -> None:
        self.get_response = get_response

    def __call__(self, request: HttpRequest) -> HttpResponse:
        request.subscription = None  # type: ignore[attr-defined]
        request.subscription_plan_slug = "free"  # type: ignore[attr-defined]

        # Authentication runs lazily in DRF, so request.user here is the
        # Django AnonymousUser for unauthenticated requests; we tolerate that.
        user = getattr(request, "user", None)
        if user and user.is_authenticated:
            sub = get_active_subscription(user)
            if sub:
                request.subscription = sub  # type: ignore[attr-defined]
                request.subscription_plan_slug = sub.plan.slug  # type: ignore[attr-defined]

        return self.get_response(request)
```

- **Lines 21–31:** The comment acknowledges DRF's lazy auth — yet still leaves `request.subscription = None` and `subscription_plan_slug = "free"` for JWT and API-key clients because DRF hasn't authenticated them yet!

<!-- source: apps/subscriptions/permissions.py:19-37 -->
```python
class HasFeature(BasePermission):
    """Plan-feature gate. Use as `permission_classes = [HasFeature('api_keys')]`.

    Instantiating with an arg requires this factory pattern:
        permission_classes = [HasFeature.with_key("api_keys")]
    """

    feature_key: str = ""
    message = "Your current plan does not include this feature."

    @classmethod
    def with_key(cls, key: str):
        return type(f"HasFeature_{key}", (cls,), {"feature_key": key})

    def has_permission(self, request: Request, view: APIView) -> bool:
        sub = getattr(request, "subscription", None)
        if not sub or not sub.is_active:
            return False
        return bool(sub.plan.features.get(self.feature_key))
```

- **Line 31:** Uses Python's 3-argument `type(name, bases, dict)` to dynamically create a **class** subclassing `HasFeature` with `feature_key` baked in, because DRF instantiates every entry inside `permission_classes` with `perm()`.

## If it didn't work

| You see | It means | Fix |
|---|---|---|
| `TypeError: 'HasFeature' object is not callable` | Used `HasFeature("api_keys")` (copying the outdated line 20 docstring) instead of `HasFeature.with_key("api_keys")`. | Use `permission_classes = [HasFeature.with_key("api_keys")]`. |
| QuotaExceeded doesn't block HTTP requests right now | `record_request()` is called only from `RequestAnalyticsMiddleware` *after* the view returns, where exceptions are swallowed! | To enforce hard quota blocks, check quota up-front before the view runs (as the comment in `apps/analytics/middleware.py:63-65` explains). |
| `ValueError: day is out of range for month` on Feb 29 | Free plan sets `start.replace(year=start.year + 50)`. | Replace with `start + timedelta(days=365 * 50)` or `dateutil.relativedelta` if modifying in a fork. |

## Quiz

1. Why does `record_request()` use `models.F("requests_used") + 1` instead of `quota.requests_used += 1; quota.save()`?
2. What happens today if you add `permission_classes = [IsAuthenticated, HasFeature.with_key("advanced_analytics")]` to a view and call it with a **Pro** user's JWT?
3. Why does `expire_due_subscriptions()` place `with transaction.atomic():` *inside* the `for sub in qs` loop instead of wrapping the entire loop?

---

**Previous:** [5.1 · Plans, subscriptions, and usage quotas](01-plans-subscriptions-and-quotas.md) · **Next:** [5.3 · API key model and DRF auth class](03-api-keys-model-and-drf-auth.md)

<details><summary>Quiz answers</summary>

1. `F("requests_used") + 1` performs the addition atomically inside PostgreSQL, preventing lost increments when two concurrent requests read the same old count and overwrite each other.
2. It returns `403 Forbidden`! `HasFeature` reads `request.subscription`, which `SubscriptionContextMiddleware` left as `None` because DRF JWT authentication hadn't run yet during middleware entry.
3. Putting the transaction inside the loop ensures one failing subscription logs an error and rolls back only that single user, instead of rolling back every other expired subscription in the batch.

</details>
