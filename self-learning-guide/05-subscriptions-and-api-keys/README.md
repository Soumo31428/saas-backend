# Part 5 · Subscriptions and API Keys

**Time:** about 2 hr 5 min · **Before this:** [Part 4 · Users and Authentication](../04-users-and-auth/README.md)

This part shows how the SaaS enforces paid tiers, database-level uniqueness, atomic usage counters, feature flags, and hashed `sk_live_...` API keys—including how API keys plug directly into DRF authentication.

| # | Lesson | Focus |
| --- | --- | --- |
| 5.1 | [Plans, Subscriptions, Quotas, and Seeding](01-plans-subscriptions-and-quotas.md) | `Plan`, `Subscription` partial unique constraint, `UsageQuota`, `seed_plans.py` |
| 5.2 | [Subscription Services, Middleware, and API](02-subscription-services-middleware-and-api.md) | `subscribe`/`cancel`/`record_request`/`expire_due_subscriptions`, `SubscriptionContextMiddleware`, `HasFeature` |
| 5.3 | [API Keys Model and DRF Authentication](03-api-keys-model-and-drf-auth.md) | `APIKey`, `sk_live_` prefix + SHA-256, `APIKeyAuthentication`, `schema.py` |
| 5.4 | [API Key Lifecycle and Endpoints](04-api-key-lifecycle-and-endpoints.md) | `IssuedKey`, plan limits, `select_for_update` rotation, and docstring-vs-code auth note |

---

Back to [Guide Home](../README.md) · Previous: [Part 4](../04-users-and-auth/README.md) · Next part: [Part 6 · Analytics and Dashboard](../06-analytics-and-dashboard/README.md)
