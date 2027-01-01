# 5.2 · Subscription Services, Middleware, and API

**Time:** 35 min · **Before this:** [5.1 · Plans, Subscriptions, Quotas, and Seeding](01-plans-subscriptions-and-quotas.md) · **Part:** [Part 5](README.md)

**You will learn:**
- How `subscribe`, `cancel`, `record_request`, and `expire_due_subscriptions` keep the one-active-subscription invariant safe
- How **atomic `F()` increments** prevent lost counts (plus the check-then-update edge case)
- **Real bug #2**: why `SubscriptionContextMiddleware` leaves `request.subscription` as `None` for JWT/API-key calls
- How `HasFeature.with_key("api_keys")` dynamically creates a DRF permission class

## Read

Every state change in `apps/subscriptions/services.py` is carefully ordered: **cancel or expire the old active subscription *before* inserting the new active one**, all wrapped in `@transaction.atomic`. If you flipped those two lines, PostgreSQL's partial unique constraint would reject the insert!

### How atomic `F()` works

Suppose `requests_used` is `100`, and two requests finish at the exact same millisecond:
- **Unsafe Python style**: both read `100`, compute `100 + 1`, and save `101` → **lost increment!**
- **Atomic SQL style (`F()`)**: `UsageQuota.objects.filter(pk=quota.pk).update(requests_used=models.F("requests_used") + 1)` emits `UPDATE ... SET requests_used = requests_used + 1` → PostgreSQL guarantees the result is **`102`**!

*(Calm edge case: in `record_request`, lines 123–128 check `quota.requests_used >= limit` in Python before running the `F()` update, so two simultaneous requests right at `limit - 1` could both pass the check. Still, the counter itself never loses an increment!)*

### Three subtle real-world details in this app

1. **Leap-day edge case (`services.py:102`)**: For non-expiring Free plans, `_create_subscription` computes `start.replace(year=start.year + 50)`. If a user registers on **Feb 29** (e.g., 2028-02-29), 2078 is not a leap year, so `.replace(year=2078)` raises `ValueError: day is out of range for month`! (Compare with `tests/factories.py:80`, which used `+ timedelta(days=365 * 50)` instead.)
2. **`SubscriptionContextMiddleware` runs before DRF auth (`middleware.py:23-31`)**: The middleware explicitly comments *"Authentication runs lazily in DRF, so request.user here is the Django AnonymousUser"*. That means for stateless JWT and API-key calls, `request.subscription` stays `None` and `request.subscription_plan_slug` stays `"free"`! Consequently:
   - `PlanScopedUserThrottle` buckets Pro/Enterprise JWT/API-key users under `plan_free` (`60/min`).
   - `HasActiveSubscription` and `HasFeature` (neither currently attached to any view) would deny JWT/API-key users unless `request.subscription` were resolved inside DRF permission/throttle time instead.
3. **Endpoints (`apps/subscriptions/urls.py`)**:
   - `GET /api/v1/subscriptions/plans/` — public (`permission_classes = []`, `authentication_classes = []`)
   - `GET /api/v1/subscriptions/me/` — current active subscription + `current_quota`
   - `POST /api/v1/subscriptions/subscribe/` — body `{"plan_slug": "pro"}` (no payment gateway—demo SaaS upgrades directly!)
   - `POST /api/v1/subscriptions/cancel/` — cancels current plan and re-enrolls in Free

## Do

1. Read the service, middleware, and permission excerpts below (`apps/subscriptions/`).
2. Open `apps/subscriptions/serializers.py` and `apps/subscriptions/views.py` to see how `SubscriptionSerializer.get_current_quota` attaches quota info.
3. On paper, trace `expire_due_subscriptions()` when 2 users have expired Pro subscriptions and 1 fails inside the loop (notice the `with transaction.atomic():` is *inside* the `for` loop!).

## Check

- Putting `with transaction.atomic():` *inside* the `for` loop ensures that if expiring user #1 raises an exception, user #1 rolls back and logs an error, while user #2 still expires cleanly!
- Notice `HasFeature.with_key("api_keys")` uses Python's built-in 3-argument `type(name, bases, attrs)` to manufacture a subclass on the fly because DRF expects permission *classes* (not instances) in `permission_classes = [...]`.

## Line by line

### Piece 1: `apps/subscriptions/services.py` (state transitions & quota)

<!-- source: apps/subscriptions/services.py:41-172 -->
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


# ---------------------------------------------------------------------------
# Usage accounting
# ---------------------------------------------------------------------------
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

- **Lines 47–48** · Rejects subscribing to your *current* plan with `409 Conflict`.
- **Lines 51–55** · Must run *before* `_create_subscription` to satisfy `uniq_active_subscription_per_user`.
- **Line 102** · Leap-day caveat (`start.replace(year=start.year + 50)` fails on Feb 29).
- **Lines 132–134** · Atomic `F("requests_used") + 1` update in PostgreSQL.
- **Line 160** · `expires_at__isnull=False` ensures perpetual Free plans (`expires_at=None`) are never expired.

### Piece 2: `apps/subscriptions/middleware.py` & `permissions.py`

<!-- source: apps/subscriptions/middleware.py:1-33 -->
```python
"""Attaches subscription context to each authenticated request.

Runs after AuthenticationMiddleware and before permission checks. The result
is cached per-request so downstream throttles, permissions, and analytics
don't each re-query.
"""
from __future__ import annotations

from collections.abc import Callable

from django.http import HttpRequest, HttpResponse

from .selectors import get_active_subscription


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

- **Middleware lines 24–27** · Because DRF runs JWT/API-key auth *later*, `user.is_authenticated` is `False` here for stateless API calls—making `request.subscription` stay `None` and `request.subscription_plan_slug` stay `"free"`.
- **Permissions line 31** · `type(f"HasFeature_{key}", (cls,), {"feature_key": key})` dynamically creates a class like `HasFeature_api_keys` inheriting from `HasFeature`.

## If it didn't work

| You see | It means | Fix |
| --- | --- | --- |
| `409` `already_subscribed` when posting `{"plan_slug": "free"}` as a Free user | Users are auto-enrolled in Free on registration. | Subscribe to `"pro"` or `"enterprise"` instead. |
| `HasFeature.with_key("api_keys")` always returns `403` on JWT calls | `request.subscription` is `None` because `SubscriptionContextMiddleware` ran before DRF auth. | Know that attaching `HasFeature` directly to a JWT-only view would need a DB/claim lookup inside `has_permission`. |

## Quiz

1. Why does `record_request()` use `models.F("requests_used") + 1` instead of `quota.requests_used += 1; quota.save()`?
2. Why does `expire_due_subscriptions()` put `with transaction.atomic():` *inside* the `for` loop instead of decorating the whole function?
3. What happens on `POST /api/v1/subscriptions/subscribe/` for a Pro user who tries to authenticate at `600/min` via `Authorization: Bearer <jwt>` in the current codebase?

---

**Previous:** [5.1 · Plans, Subscriptions, Quotas, and Seeding](01-plans-subscriptions-and-quotas.md) · **Next:** [5.3 · API Keys Model and DRF Authentication](03-api-keys-model-and-drf-auth.md)

<details><summary>Quiz answers</summary>

1. `F("requests_used") + 1` executes the addition atomically inside PostgreSQL, preventing lost updates when two concurrent requests read the same old count before saving.
2. Wrapping each subscription separately means a failure on one user's record rolls back only that user and gets logged, allowing the sweep to finish expiring everyone else.
3. Because `SubscriptionContextMiddleware` runs before DRF's JWT authentication, `request.subscription_plan_slug` stays `"free"`, so `PlanScopedUserThrottle` applies the `plan_free` (`60/min`) bucket rather than `plan_pro` (`600/min`).

</details>
