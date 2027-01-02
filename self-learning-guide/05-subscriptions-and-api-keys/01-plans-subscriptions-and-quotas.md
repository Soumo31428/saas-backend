# 5.1 · Plans, Subscriptions, and Usage Quotas

**Time:** 30 minutes · **Before this:** [Part 4 Index](../04-users-and-auth/README.md) · **Part:** [Part 5](README.md)

**You will learn:**
- The three canonical subscription tiers seeded by `seed_plans`.
- How PostgreSQL's **partial unique constraint** guarantees at most **one active subscription per user** even under race conditions.
- How `UsageQuota` models billing windows and the `-1` unlimited sentinel.

## Read

Think of these three models like a **gym membership system**:
- `Plan` = the printed brochure (`Free`, `Pro`, `Enterprise`) describing price, monthly visit cap, max guest passes (`max_api_keys`), and a JSON bag of feature flags (`features`).
- `Subscription` = your personal contract pointing to one `Plan` (`on_delete=models.PROTECT` so nobody can accidentally delete a `Plan` while customers are on it!). You can have *many* past `canceled` or `expired` contracts, **but at most one `active` contract** at any moment.
- `UsageQuota` = the punch card for one billing window (`period_start` to `period_end`), counting `requests_used`.

### Canonical plans (`apps/subscriptions/management/commands/seed_plans.py`)

| Plan | `slug` | Price | `request_quota` | `rate_limit_per_minute` | `max_api_keys` | `duration_days` | `features` JSON |
|---|---|---|---|---|---|---|---|
| Free | `free` | `$0.00` | `1,000` | `60` | `1` | `0` (perpetual) | `{"api_keys": True, "advanced_analytics": False}` |
| Pro | `pro` | `$29.00` | `100,000` | `600` | `10` | `30` | `{"api_keys": True, "advanced_analytics": True}` |
| Enterprise | `enterprise` | `$299.00` | `0` (unlimited) | `6,000` | `100` | `30` | `{"api_keys": True, "advanced_analytics": True, "sso": True, "priority_support": True}` |

Notice a detail between the DB and settings: `Plan.rate_limit_per_minute` is stored in PostgreSQL and exposed in the API, **while** actual DRF throttling reads `REST_FRAMEWORK["DEFAULT_THROTTLE_RATES"]` in `config/settings/base.py:202-207`! Changing `rate_limit_per_minute` in Django Admin alone does not change the throttle limit.

Also note: `seed_plans` is **idempotent** (`update_or_create` keyed on `slug`), so Docker `entrypoint.sh` and pytest's `autouse` fixture can safely run it over and over without creating duplicate plans. In Django Admin (`apps/subscriptions/admin.py`), `PlanAdmin`, `SubscriptionAdmin`, and `UsageQuotaAdmin` expose all three models with read-only UUIDs and timestamps.

## Do

1. Open `apps/subscriptions/models.py`, `apps/subscriptions/admin.py`, and `apps/subscriptions/management/commands/seed_plans.py`.
2. Open `apps/subscriptions/migrations/0002_initial.py` and confirm the partial unique constraint `uniq_active_subscription_per_user` and `uniq_quota_per_period` are baked directly into the database migration (not just Python checks!).

## Check

Confirm from the files you opened:
- `Subscription.Meta.constraints` contains `UniqueConstraint(fields=["user"], condition=models.Q(status="active"), name="uniq_active_subscription_per_user")`.
- `UsageQuota.Meta.constraints` contains `UniqueConstraint(fields=["subscription", "period_start"], name="uniq_quota_per_period")`.
- `seed_plans.py` sets `currency = "USD"` and `is_active = True` for all three plans.

## Line by line

### Piece 1 — `apps/subscriptions/models.py` (`Plan` & `Subscription`)

<!-- source: apps/subscriptions/models.py:20-48 -->
```python
class Plan(BaseModel):
    """A purchasable plan.

    `features` is a JSON blob of feature flags (e.g. {"api_keys": True,
    "advanced_analytics": False}). Marketing can add tiers without migrations.
    """

    name = models.CharField(max_length=120)
    slug = models.SlugField(max_length=64, unique=True, db_index=True)
    description = models.TextField(blank=True)
    price = models.DecimalField(max_digits=10, decimal_places=2, default=Decimal("0"))
    currency = models.CharField(max_length=3, default="USD")
    # Request quota per billing period; 0 = unlimited
    request_quota = models.PositiveIntegerField(default=0)
    # Rate limit per minute; 0 = unlimited
    rate_limit_per_minute = models.PositiveIntegerField(default=60)
    # Allowed API keys
    max_api_keys = models.PositiveIntegerField(default=1)
    # Duration of one billing period in days. 0 = perpetual (free tier).
    duration_days = models.PositiveIntegerField(default=30)
    features = models.JSONField(default=dict, blank=True)
    is_active = models.BooleanField(default=True)

    class Meta:
        db_table = "subscriptions_plan"
        ordering = ["price"]

    def __str__(self) -> str:
        return f"{self.name} ({self.slug})"
```

- **Line 30:** Always uses `DecimalField` (never `FloatField`!) for money, avoiding binary floating-point bugs like `0.1 + 0.2 == 0.30000000000000004`.
- **Line 40:** `default=dict` (callable, no parentheses — same reason as `uuid.uuid4`!). If you used `default={}`, Django would warn or share mutable state.

<!-- source: apps/subscriptions/models.py:58-103 -->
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
```

- **Line 66:** `on_delete=models.PROTECT` blocks deleting a `Plan` while any `Subscription` points to it (mark `is_active=False` instead to retire a plan!).
- **Lines 83–87:** A **partial unique constraint** applies `UNIQUE(user_id)` *only* to rows matching `WHERE status = 'active'`. Two concurrent "upgrade" requests cannot leave a user double-subscribed—PostgreSQL raises `IntegrityError` on the second insert.
- **Lines 97–102:** `sub.is_active` checks *both* `status == "active"` **and** `expires_at` not passed—stricter than the raw DB column alone!

### Piece 2 — `apps/subscriptions/models.py` (`UsageQuota`)

<!-- source: apps/subscriptions/models.py:106-148 -->
```python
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

- **Lines 136–141:** When `request_quota == 0` (Enterprise), `quota_remaining` returns `-1` ("unlimited sentinel") so frontends can distinguish "unlimited" from "0 requests left".
- **Lines 145–148:** Note `plan.duration_days or 30` treats `0` (Free perpetual) as a 30-day *quota* window if rotated, whereas `_create_subscription()` creates the initial Free quota window for 50 years (see Lesson 5.2!).

### Piece 3 — `apps/subscriptions/management/commands/seed_plans.py`

<!-- source: apps/subscriptions/management/commands/seed_plans.py:13-82 -->
```python
PLANS = [
    {
        "name": "Free",
        "slug": PlanSlug.FREE,
        "description": "Get started for free. Limited quota, basic features.",
        "price": Decimal("0.00"),
        "request_quota": 1_000,
        "rate_limit_per_minute": 60,
        "max_api_keys": 1,
        "duration_days": 0,  # perpetual
        "features": {"api_keys": True, "advanced_analytics": False},
    },
    {
        "name": "Pro",
        "slug": PlanSlug.PRO,
        "description": "For growing teams. Higher quota, more keys, full analytics.",
        "price": Decimal("29.00"),
        "request_quota": 100_000,
        "rate_limit_per_minute": 600,
        "max_api_keys": 10,
        "duration_days": 30,
        "features": {"api_keys": True, "advanced_analytics": True},
    },
    {
        "name": "Enterprise",
        "slug": PlanSlug.ENTERPRISE,
        "description": "Unlimited usage and dedicated support.",
        "price": Decimal("299.00"),
        "request_quota": 0,  # unlimited
        "rate_limit_per_minute": 6_000,
        "max_api_keys": 100,
        "duration_days": 30,
        "features": {
            "api_keys": True,
            "advanced_analytics": True,
            "sso": True,
            "priority_support": True,
        },
    },
]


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

- **Lines 61–75:** `update_or_create(slug=spec["slug"], defaults=...)` updates existing plans in place when prices/limits change and inserts them only if missing. That's what makes running `seed_plans` on every container start completely safe.

## If it didn't work

| You see | It means | Fix |
|---|---|---|
| `IntegrityError: duplicate key value violates unique constraint "uniq_active_subscription_per_user"` | Code tried to insert a second `status="active"` row without canceling the first. | Cancel or expire the old active row first inside `@transaction.atomic` (like `services.subscribe()` does). |
| Changing `Plan.rate_limit_per_minute` in Django Admin didn't change throttling | `PlanScopedUserThrottle` reads `REST_FRAMEWORK["DEFAULT_THROTTLE_RATES"]`, not the DB column. | Update `config/settings/base.py:203-208` (or modify the throttle to read `plan.rate_limit_per_minute`). |
| `quota_remaining` returns `-1` for Enterprise users | Not a bug — `-1` is the documented sentinel meaning "unlimited". | Check `request_quota == 0` or `quota_remaining == -1` in client UI code. |

## Quiz

1. Why is `Subscription.plan` defined with `on_delete=models.PROTECT` instead of `CASCADE`?
2. How does `uniq_active_subscription_per_user` let a user have 5 old `canceled` subscriptions and 1 `active` subscription, while rejecting a 2nd `active` one?
3. Why does `Plan.price` use `DecimalField` instead of `FloatField`?

---

**Previous:** [Part 5 Index](README.md) · **Next:** [5.2 · Subscription services, middleware, and API](02-subscription-services-middleware-and-api.md)

<details><summary>Quiz answers</summary>

1. With `CASCADE`, deleting a `Plan` row in Admin would silently wipe out every customer's `Subscription` history and quotas. `PROTECT` prevents deletion while subscriptions reference it.
2. It is a partial unique constraint (`condition=models.Q(status="active")`), so PostgreSQL only checks uniqueness of `user_id` among rows whose `status` equals `"active"`.
3. `FloatField` uses binary floating-point arithmetic, which introduces tiny rounding errors in base-10 currency calculations. `DecimalField` stores exact decimal digits.

</details>
