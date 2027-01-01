# Part 6 · Analytics and Dashboard

**Time:** about 1 hr 20 min · **Before this:** [Part 5 · Subscriptions and API Keys](../05-subscriptions-and-api-keys/README.md)

This part traces how authenticated API calls get logged into an append-only audit table, aggregated into daily rollups, and served back to users (and staff) through eight dashboard endpoints.

| # | Lesson | Focus |
| --- | --- | --- |
| 6.1 | [Request Logging Middleware and Models](01-request-logging-middleware-and-models.md) | `RequestLog`, `DailyUsage`, `RequestAnalyticsMiddleware`, dead check & `response_ms=0` |
| 6.2 | [Aggregation Selectors and Rollups](02-aggregation-selectors-and-rollups.md) | `_scope`, `usage_summary`, zero-filled `daily_chart`, `monthly_chart`, `rollup_daily_usage` |
| 6.3 | [Dashboard and Staff Endpoints](03-dashboard-and-staff-endpoints.md) | `_parse_int_param`, 5 user-scoped views, 3 staff-only system views |

---

Back to [Guide Home](../README.md) · Previous: [Part 5](../05-subscriptions-and-api-keys/README.md) · Next part: [Part 7 · Async Ops, Testing, and Capstone](../07-async-ops-testing-and-capstone/README.md)
