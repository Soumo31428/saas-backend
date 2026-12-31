# Module 04 — Subscriptions and API Keys (`apps/subscriptions`, `apps/api_keys`)

**Why this module matters:** This is the SaaS monetization and machine-client layer: enforcing one active plan per user in Postgres, tracking per-period quotas atomically, applying plan-scoped throttling, and issuing hashed API keys safely.

**Prerequisites:** [Module 03 — Identity and Authentication](../03-identity-and-authentication/README.md).

**Paths & symbols covered:**
- `apps/subscriptions/`: `models.py`, `selectors.py`, `services.py`, `middleware.py`, `permissions.py`, `serializers.py`, `views.py`, `urls.py`, `admin.py`, `management/commands/seed_plans.py`
- `apps/common/throttling.py` (`PlanScopedUserThrottle`)
- `apps/api_keys/`: `models.py`, `authentication.py`, `schema.py`, `services.py`, `serializers.py`, `views.py`, `urls.py`, `apps.py`

## Lessons

1. [04.1 Plans, subscriptions, partial unique constraint, and quotas](04.1-plans-subscriptions-and-quotas.md) — Canonical tiers, `seed_plans`, safe transitions, atomic `F()` quota increments, and expiry.
2. [04.2 Subscription context middleware, feature gates, and throttling](04.2-subscription-context-and-throttling.md) — How middleware, permissions, and `PlanScopedUserThrottle` interact with DRF lazy auth.
3. [04.3 Hashed API keys, rotation, DRF auth class, and OpenAPI schema](04.3-api-keys-and-drf-auth.md) — Prefix lookup, constant-time compare, one-time plaintext keys, and Swagger registration.

## Completion checkpoint

You can explain why `subscribe()` cancels before creating, why `PlanScopedUserThrottle` falls back to `"free"` on JWT/API-key requests, and how `APIKeyAuthentication` verifies a key without storing plaintext.

**Next:** [Module 05 — Analytics and Dashboard](../05-analytics-and-dashboard/README.md)
