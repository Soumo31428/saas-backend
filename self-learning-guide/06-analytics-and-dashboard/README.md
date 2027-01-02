# Part 6 · Analytics & Dashboard (`apps/analytics/`, `apps/dashboard/`)

**Time:** about 90 minutes · **Before this:** [Part 5 · Subscriptions and API Keys](../05-subscriptions-and-api-keys/README.md)

Here you see how every authenticated `/api/v1/` request is logged, how daily rollups keep monthly charts fast, why a subtle middleware return-order bug forces `response_ms` to `0`, and how five customer endpoints plus three staff-only system endpoints share the same selector functions safely.

## Lessons

| # | Lesson | Focus |
|---|---|---|
| 6.1 | [Request logging middleware and models](01-request-logging-middleware-and-models.md) | `RequestLog`, `DailyUsage`, `RequestAnalyticsMiddleware`, reverse-order `_duration_ms` bug, and DRF `request.auth` caveat |
| 6.2 | [Aggregation selectors and daily rollups](02-aggregation-selectors-and-rollups.md) | `_scope(qs, user)`, `usage_summary`, zero-filled `daily_chart`, `monthly_chart`, `recent_requests`, and `rollup_daily_usage` |
| 6.3 | [Dashboard and staff endpoints](03-dashboard-and-staff-endpoints.md) | `_parse_int_param`, 5 user-scoped endpoints, 3 undocumented staff-only `/system/` endpoints, and serializers |

---

**Previous part:** [Part 5 · Subscriptions and API Keys](../05-subscriptions-and-api-keys/README.md) · **Next part:** [Part 7 · Background Jobs, Production, Testing & Capstone](../07-async-ops-testing-and-capstone/README.md)
