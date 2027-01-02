# Part 5 · Subscriptions & API Keys (`apps/subscriptions/`, `apps/api_keys/`)

**Time:** about 120 minutes · **Before this:** [Part 4 · Users and Authentication](../04-users-and-auth/README.md)

Here you learn how this SaaS monetizes access and supports programmatic machine-to-machine requests: plans, PostgreSQL partial unique constraints, usage quotas with atomic `F()` increments, plan context middleware, hashed `sk_live_...` API keys, custom DRF authentication, and atomic key rotation.

## Lessons

| # | Lesson | Focus |
|---|---|---|
| 5.1 | [Plans, subscriptions, and usage quotas](01-plans-subscriptions-and-quotas.md) | `Plan`, `Subscription` partial unique index, `UsageQuota`, `seed_plans`, and `admin.py` |
| 5.2 | [Subscription services, middleware, and API](02-subscription-services-middleware-and-api.md) | `subscribe`/`cancel`/`record_request`/`expire_due_subscriptions`, `SubscriptionContextMiddleware` timing quirk, `HasFeature`, and 4 endpoints |
| 5.3 | [API key model and DRF auth class](03-api-keys-model-and-drf-auth.md) | `APIKey` prefix + SHA-256 hash, `APIKeyAuthentication`, `from None` safety, `request.auth`, and OpenAPI `schema.py` |
| 5.4 | [API key lifecycle and endpoints](04-api-key-lifecycle-and-endpoints.md) | Plan key caps, plaintext-once serializer, atomic `rotate_api_key` with `select_for_update`, and docstring vs auth note |

---

**Previous part:** [Part 4 · Users and Authentication](../04-users-and-auth/README.md) · **Next part:** [Part 6 · Analytics and Dashboard](../06-analytics-and-dashboard/README.md)
