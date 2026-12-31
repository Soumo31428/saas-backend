# SaaS Backend API — Self-Learning Guide

A complete, prerequisite-aware course for understanding **this existing repository** from entry points to end-to-end runtime flows. It is documentation-only: every lesson teaches the code that is already on disk, with safe reading and trace exercises instead of rebuilding the app from scratch.

> **Style note:** Follows the numbered progression, course map, checklist, and **Read → Do → Check → Line by line → If it didn't work → Quiz** lesson rhythm referenced by the `repo-self-learning-guide` skill, adapted completely to `saas-backend-api`.

## What this project does

`saas-backend-api` is a Django 5 + Django REST Framework 3.15 multi-tenant SaaS backend supporting:

- **Email-based user identity and RBAC** (`apps.users`: `User`, `UserRole`, `UserManager`).
- **JWT + session tracking + hashed one-shot tokens** (`apps.authentication`: registration, email verification, password reset, refresh rotation, logout blacklist).
- **Subscription tiers, usage quotas, and plan-aware throttling** (`apps.subscriptions`: `Plan`, `Subscription`, `UsageQuota`, `seed_plans`).
- **Hashed API keys with prefix lookup and constant-time comparison** (`apps.api_keys`: `APIKey`, `APIKeyAuthentication`, OpenAPI extension).
- **Append-only request audit log and daily rollups** (`apps.analytics`: `RequestLog`, `DailyUsage`, `RequestAnalyticsMiddleware`, `rollup_daily_usage`).
- **Customer and staff dashboard endpoints** (`apps.dashboard`: user-scoped overview/charts/recent logs and staff-only system-wide endpoints).
- **Background work and operations** (Celery 5 + `django-celery-beat` + `django-celery-results`, Mailhog email templates, Docker Compose dev/prod topologies, Nginx, Gunicorn, Sentry, GitHub Actions CI).

For the full project overview and setup commands, see the root [README.md](../README.md).

## Reference docs

- [architecture-map.md](architecture-map.md) — module boundaries, dependency direction, and real runtime caveats.
- [execution-flows.md](execution-flows.md) — verified end-to-end request and background-task traces.
- [glossary.md](glossary.md) — project-specific terms and code identifiers.
- [progress.md](progress.md) — compact study checklist tracking completed, current, and next lessons.
- [open-questions.md](open-questions.md) — confirmed code-vs-doc mismatches and items marked `Needs verification`.

## Course map

| Part | Module | Prerequisite | Lessons | What you will understand |
|---|---|---|---|---|
| 0 | [00-start-here](00-start-here/README.md) | None | 2 | How to study safely, folder layout, and runtime entry points |
| 1 | [01-configuration-and-runtime](01-configuration-and-runtime/README.md) | Part 0 | 2 | Split settings, env vars, root URL routing, Docker startup |
| 2 | [02-shared-foundation](02-shared-foundation/README.md) | Part 1 | 3 | Base models, crypto helpers, error/success envelopes, middleware, DRF defaults |
| 3 | [03-identity-and-authentication](03-identity-and-authentication/README.md) | Part 2 | 3 | Custom `User`, RBAC, hashed tokens, JWT claims, sessions, logout |
| 4 | [04-subscriptions-and-api-keys](04-subscriptions-and-api-keys/README.md) | Part 3 | 3 | Plans, partial unique constraints, quotas, middleware/throttle timing, API keys |
| 5 | [05-analytics-and-dashboard](05-analytics-and-dashboard/README.md) | Part 4 | 2 | Post-response request logging, daily rollups, user vs. staff dashboards |
| 6 | [06-async-jobs-and-operations](06-async-jobs-and-operations/README.md) | Part 5 | 2 | Celery tasks, HTML/text email templates, prod compose, Nginx, security baseline |
| 7 | [07-testing-and-end-to-end-traces](07-testing-and-end-to-end-traces/README.md) | Part 6 | 2 | Pytest fixtures, factories, CI jobs, full end-to-end traces, debugging |

## Progress checklist

### Part 0 — Start here
- [ ] [00.1 How to use this guide](00-start-here/00.1-how-to-use-this-guide.md)
- [ ] [00.2 Project map and runtime entry points](00-start-here/00.2-project-map-and-entry-points.md)

### Part 1 — Configuration and runtime
- [ ] [01.1 Split settings and environment boundaries](01-configuration-and-runtime/01.1-settings-split-and-env.md)
- [ ] [01.2 URL routing, Docker Compose, and container startup](01-configuration-and-runtime/01.2-urls-docker-and-startup.md)

### Part 2 — Shared foundation (`apps/common`)
- [ ] [02.1 Abstract base models, validators, and crypto helpers](02-shared-foundation/02.1-base-models-and-crypto-helpers.md)
- [ ] [02.2 Domain exceptions and JSON response envelopes](02-shared-foundation/02.2-exceptions-and-response-envelopes.md)
- [ ] [02.3 Request middleware, pagination, permissions, and DRF defaults](02-shared-foundation/02.3-middleware-and-drf-defaults.md)

### Part 3 — Identity and authentication (`apps/users`, `apps/authentication`)
- [ ] [03.1 Custom User model, manager, RBAC, and profile endpoints](03-identity-and-authentication/03.1-custom-user-and-rbac.md)
- [ ] [03.2 Registration, email verification, and password reset tokens](03-identity-and-authentication/03.2-registration-and-hashed-tokens.md)
- [ ] [03.3 JWT claims, login sessions, refresh rotation, and logout](03-identity-and-authentication/03.3-jwt-login-refresh-and-sessions.md)

### Part 4 — Subscriptions and API keys (`apps/subscriptions`, `apps/api_keys`)
- [ ] [04.1 Plans, subscriptions, partial unique constraint, and quotas](04-subscriptions-and-api-keys/04.1-plans-subscriptions-and-quotas.md)
- [ ] [04.2 Subscription context middleware, feature gates, and throttling](04-subscriptions-and-api-keys/04.2-subscription-context-and-throttling.md)
- [ ] [04.3 Hashed API keys, rotation, DRF auth class, and OpenAPI schema](04-subscriptions-and-api-keys/04.3-api-keys-and-drf-auth.md)

### Part 5 — Analytics and dashboard (`apps/analytics`, `apps/dashboard`)
- [ ] [05.1 Request audit middleware, `RequestLog`, and `DailyUsage` rollups](05-analytics-and-dashboard/05.1-request-logging-and-daily-rollups.md)
- [ ] [05.2 User-scoped and staff-only dashboard endpoints](05-analytics-and-dashboard/05.2-user-and-staff-dashboard-endpoints.md)

### Part 6 — Async jobs and operations
- [ ] [06.1 Celery tasks, beat scheduler, and email templates](06-async-jobs-and-operations/06.1-celery-tasks-and-email-templates.md)
- [ ] [06.2 Production topology, Nginx, Gunicorn, Sentry, and secret scanning](06-async-jobs-and-operations/06.2-production-topology-and-security.md)

### Part 7 — Testing and end-to-end traces
- [ ] [07.1 Pytest fixtures, factories, test settings, and CI pipeline](07-testing-and-end-to-end-traces/07.1-pytest-fixtures-and-ci-pipeline.md)
- [ ] [07.2 End-to-end traces and debugging exercises](07-testing-and-end-to-end-traces/07.2-end-to-end-traces-and-debugging.md)

## Rules for safe study

- **Do not read `.env`** or paste real credentials anywhere. This guide references only `.env.example` and setting names.
- **No app edits are required.** Every `Do` section is a read, trace, or predict exercise. Shell commands shown in lessons are clearly marked **Optional (not run by this guide)** and come strictly from `Makefile`, `README.md`, or `.github/workflows/ci.yml`.
- Start at [00.1 How to use this guide](00-start-here/00.1-how-to-use-this-guide.md).
