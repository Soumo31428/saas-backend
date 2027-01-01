# 5.1 · Plans, Subscriptions, Quotas, and Seeding

**Time:** 30 min · **Before this:** [Part 5 Index](README.md) · **Part:** [Part 5](README.md)

**You will learn:**
- How `Plan`, `Subscription`, and `UsageQuota` model tiers, billing periods, and **feature flags**
- Why `Subscription` uses a **partial unique constraint** instead of a plain `unique=True`
- Why `seed_plans.py` is **idempotent** and what canonical tiers it creates

## Read

Three models inside `apps/subscriptions/models.py` power every tier rule in the app:

- **`Plan`**: the catalog (`Free`, `Pro`, `Enterprise`), storing price, `request_quota` (`0` = unlimited), `rate_limit_per_minute`, `max_api_keys`, `duration_days` (`0` = perpetual), and a JSON dict of **feature flags** (`{"api_keys": True, "advanced_analytics": False}`).
- **`Subscription`**: links one `User` to one `Plan` (`on_delete=models.PROTECT` stops admins from accidentally deleting a plan that users are currently on!).
- **`UsageQuota`**: tracks `requests_used` inside a `[period_start, period_end)` window so history is preserved across billing periods.

### Why a partial unique constraint?

A user may have *many* historical subscriptions (`canceled`, `expired`), **yet at most one `active` subscription at a time**. A plain `unique=True` on `user` would forbid canceling and re-subscribing! PostgreSQL's **partial unique constraint** solves that cleanly:

```text
uniq_active_subscription_per_user: UNIQUE(user) WHERE status = 'active'
```

Even if two requests try to subscribe simultaneously, the database itself rejects the second `active` row with `IntegrityError`!

### Canonical plans seeded by `seed_plans.py`

| Plan | Price | Monthly quota | Rate/min (DB column) | Max API keys | Duration |
| --- | --- | --- | --- | --- | --- |
| `free` | `$0.00` | `1,000` | `60` | `1` | `0` (perpetual) |
| `pro` | `$29.00` | `100,000` | `600` | `10` | `30` days |
| `enterprise` | `$299.00` | `0` (unlimited) | `6,000` | `100` | `30` days |

Notice **idempotency**: `seed_plans.py` calls `Plan.objects.update_or_create(slug=..., defaults=...)`, so running it once or 100 times on container startup produces the exact same 3 rows without duplicates!

> **Subtle repo detail:** `Plan.rate_limit_per_minute` is stored in the database, whereas `PlanScopedUserThrottle` (`apps/common/throttling.py`) reads rates from `REST_FRAMEWORK["DEFAULT_THROTTLE_RATES"]` in `config/settings/base.py` instead of from this column!

## Do

1. Read `apps/subscriptions/models.py` and `apps/subscriptions/management/commands/seed_plans.py` below.
2. Read `apps/subscriptions/selectors.py` and `apps/subscriptions/admin.py`.
3. Check the `quota_remaining` property in `models.py:134-139`: what does it return when `request_quota == 0` (Enterprise) vs when `request_quota == 1000` and `requests_used == 1050`?

## Check

- Enterprise (`request_quota == 0`) → returns `-1` (a sentinel meaning "unlimited").
- Over-limit (`1000 - 1050 = -50`) → `max(0, -50)` returns `0` (never a confusing negative remaining count).

## Line by line

### Piece 1: `apps/subscriptions/models.py` (`Subscription` & `UsageQuota`)

<!-- source: apps/subscriptions/models.py:58-148 -->
```python
class Subscription(BaseModel):
    """A user's subscription instance."""

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="subscriptions",
    )
    plan = models.ForeignKey(Plan, on_delete=models.PROTECT, related_name="subscriptions")
    status = models.CharField(
        max_length=16,
        choices=SubscriptionStatus.choices,
        default=SubscriptionStatus.ACTIVE,
        db_index=True,
    )
    started_at = models.DateTimeField(default=timezone.now)
    expires_at = models.DateTimeField(null=True, blank=True)
    canceled_at = models.DateTimeField(null=True, blank=True)
    auto_renew = models.BooleanField(default=True)

    class Meta:
        db_table = "subscriptions_subscription"
        ordering = ["-created_at"]
        constraints = [
            # Only one active subscription per user
            models.UniqueConstraint(
                fields=["user"],
                condition=models.Q(status="active"),
                name="uniq_active_subscription_per_user",
            ),
        ]
        indexes = [
            models.Index(fields=["user", "status"]),
            models.Index(fields=["expires_at"]),
        ]

    def __str__(self) -> str:
        return f"{self.user_id} -> {self.plan.slug} [{self.status}]"

    @property
    def is_active(self) -> bool:
        if self.status != SubscriptionStatus.ACTIVE:
            return False
        if self.expires_at and self.expires_at <= timezone.now():
            return False
        return True


class UsageQuota(BaseModel):
    """Per-period usage counter for a subscription.

    Reset by starting a new period; never decremented mid-period. Atomic
    increments via F() expressions in services.
    """

    subscription = models.ForeignKey(
        Subscription, on_delete=models.CASCADE, related_name="quotas"
    )
    period_start = models.DateTimeField()
    period_end = models.DateTimeField()
    requests_used = models.PositiveIntegerField(default=0)

    class Meta:
        db_table = "subscriptions_usage_quota"
        ordering = ["-period_start"]
        constraints = [
            models.UniqueConstraint(
                fields=["subscription", "period_start"],
                name="uniq_quota_per_period",
            ),
        ]
        indexes = [models.Index(fields=["subscription", "period_end"])]

    @property
    def is_current(self) -> bool:
        now = timezone.now()
        return self.period_start <= now < self.period_end

    @property
    def quota_remaining(self) -> int:
        limit = self.subscription.plan.request_quota
        if limit == 0:
            return -1  # unlimited sentinel
        return max(0, limit - self.requests_used)


def default_period_window(plan: Plan, start=None) -> tuple:
    """Compute (period_start, period_end) for a plan."""
    start = start or timezone.now()
    days = plan.duration_days or 30
    return start, start + timedelta(days=days)
```

- **Line 63** · `on_delete=models.PROTECT` protects financial/plan history—you cannot delete a `Plan` referenced by any `Subscription`.
- **Lines 80–84** · Partial unique constraint enforcing the core invariant: **one active subscription per user** inside PostgreSQL itself.
- **Lines 94–100** · `is_active` checks *both* `status == "active"` AND whether `expires_at` has already passed (so an overdue subscription reports inactive even before the nightly expiry job sweeps it!).
- **Line 147** · `plan.duration_days or 30` ensures even perpetual Free plans (`duration_days == 0`) get a 30-day window if `default_period_window` is called during rotation.

### Piece 2: `apps/subscriptions/management/commands/seed_plans.py`

<!-- source: apps/subscriptions/management/commands/seed_plans.py:55-82 -->
```python
class Command(BaseCommand):
    help = "Seed canonical subscription plans (idempotent)."

    def handle(self, *args, **options) -> None:
        created = updated = 0
        for spec in PLANS:
            plan, was_created = Plan.objects.update_or_create(
                slug=spec["slug"],
                defaults={
                    "name": spec["name"],
                    "description": spec["description"],
                    "price": spec["price"],
                    "currency": "USD",
                    "request_quota": spec["request_quota"],
                    "rate_limit_per_minute": spec["rate_limit_per_minute"],
                    "max_api_keys": spec["max_api_keys"],
                    "duration_days": spec["duration_days"],
                    "features": spec["features"],
                    "is_active": True,
                },
            )
            if was_created:
                created += 1
            else:
                updated += 1
        self.stdout.write(
            self.style.SUCCESS(f"Plans seeded: {created} created, {updated} updated.")
        )
```

- **Lines 61–75** · `update_or_create(slug=..., defaults=...)` makes `python manage.py seed_plans` safe on every container boot. On the first run it prints `Plans seeded: 3 created, 0 updated.`; on subsequent runs it prints `Plans seeded: 0 created, 3 updated.` *(predicted from code)*.
- **Note**: Any manual tweaks made to Free/Pro/Enterprise in Django admin will be overwritten back to `PLANS` defaults on the next container restart because `RUN_MIGRATIONS=true` runs `seed_plans`!

## If it didn't work

| You see | It means | Fix |
| --- | --- | --- |
| `IntegrityError` mentioning `uniq_active_subscription_per_user` | You tried to create a second `status="active"` subscription without canceling/expiring the old one first. | Always go through `apps.subscriptions.services.subscribe()`, which cancels the old row inside `@transaction.atomic`. |
| Changing `Plan.rate_limit_per_minute` in admin has no effect on throttling | `PlanScopedUserThrottle` reads `REST_FRAMEWORK["DEFAULT_THROTTLE_RATES"]` instead. | Know both places exist so you never wonder why a DB edit did not change rate limits. |

## Quiz

1. Why does `Subscription` use `models.UniqueConstraint(fields=["user"], condition=models.Q(status="active"), ...)` instead of `OneToOneField`?
2. What does `UsageQuota.quota_remaining` return for an Enterprise user, and why?
3. What happens to custom edits made to the `Pro` plan in Django admin when the `web` container restarts?

---

**Previous:** [Part 5 Index](README.md) · **Next:** [5.2 · Subscription Services, Middleware, and API](02-subscription-services-middleware-and-api.md)

<details><summary>Quiz answers</summary>

1. A `OneToOneField` allows only *one* subscription row ever per user, destroying history of canceled/expired plans. The partial unique constraint keeps unlimited historical rows while guaranteeing at most one `status="active"` row.
2. `-1`, a sentinel meaning unlimited, because Enterprise sets `request_quota = 0`.
3. `scripts/entrypoint.sh` runs `python manage.py seed_plans` on startup when `RUN_MIGRATIONS=true`, and `update_or_create` resets `free`, `pro`, and `enterprise` back to the hardcoded `PLANS` defaults.

</details>
