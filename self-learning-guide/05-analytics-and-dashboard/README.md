# Module 05 — Analytics and Dashboard (`apps/analytics`, `apps/dashboard`)

**Why this module matters:** Request auditing powers both customer usage charts and staff observability. This module shows how raw request logs are captured safely, rolled up into daily aggregates, and composed into customer vs. staff endpoints.

**Prerequisites:** [Module 04 — Subscriptions and API Keys](../04-subscriptions-and-api-keys/README.md).

**Paths & symbols covered:**
- `apps/analytics/`: `models.py`, `middleware.py`, `selectors.py`
- `apps/dashboard/`: `serializers.py`, `views.py`, `urls.py`

## Lessons

1. [05.1 Request audit middleware, `RequestLog`, and `DailyUsage` rollups](05.1-request-logging-and-daily-rollups.md) — Append-only logging, failure swallowing, `_scope()`, and idempotent nightly rollups.
2. [05.2 User-scoped and staff-only dashboard endpoints](05.2-user-and-staff-dashboard-endpoints.md) — Parameter clamping, single-call overview, and why staff endpoints are separate routes.

## Completion checkpoint

You can explain why `apps/analytics/selectors.py` uses `_scope()`, trace which queries hit `RequestLog` vs. `DailyUsage`, and point out why `response_ms` is recorded as `0` under the current middleware order.

**Next:** [Module 06 — Async Jobs and Operations](../06-async-jobs-and-operations/README.md)
