# SaaS Backend API: A Self-Learning Guide

**Start here. Read this page first.**

Welcome! If you know basic Python—variables, functions, loops, dictionaries, and simple classes—this course teaches you how **this exact repository** works from top to bottom. You will be able to read every app, trace every HTTP request from start to finish, spot real-world quirks in the code, and know how every feature is tested and deployed.

---

## What this project does

This repository is the backend server (no frontend UI) for a **SaaS** (Software as a Service) product where customers sign up, choose a subscription plan (`Free`, `Pro`, or `Enterprise`), get API keys, and track their API usage on a dashboard.

It provides:
- **Account and authentication APIs**: signup, email verification, login with JWT tokens, token refresh with rotation, logout with blacklisting, password reset, and active session listing/revocation.
- **User profile and role management**: custom email-based `User` model with `customer`, `staff`, and `admin` roles, profile updates, password changes, and a staff-only user list.
- **Subscriptions and quotas**: database-backed plans (`Free`, `Pro`, `Enterprise`), one active subscription per user (enforced by PostgreSQL), plan upgrades/downgrades/cancellations, per-period request quota tracking, plan-based rate throttling, and an expiry sweep task.
- **API keys**: prefixed `sk_live_...` keys stored only as SHA-256 hashes (shown in plaintext once), per-plan key limits, revocation, rotation, and a custom DRF authentication class.
- **Request analytics and dashboards**: append-only request logs (`RequestLog`), nightly daily rollups (`DailyUsage`), five user-scoped dashboard endpoints, and three staff-only system-wide dashboard endpoints.
- **Background jobs and email templates**: Celery tasks for verification emails, password-reset emails (HTML + plaintext), subscription expiry, and daily usage rollups.
- **Interactive API docs and operations**: auto-generated OpenAPI 3 schema (Swagger UI and Redoc), request ID tracing, uniform error envelopes, Docker Compose stacks for dev and prod, Nginx reverse proxy config, gitleaks secret scanning, and a 5-job GitHub Actions CI pipeline.

---

## How to use this guide

1. **Study in order.** Start at Part 0 and move forward one lesson at a time. Each lesson builds on earlier ones.
2. **Every lesson follows the same six sections:**
   - **Read** — the idea in plain English, with analogies and small diagrams.
   - **Do** — exact files to open and commands or tracing exercises to try (read-only or in a scratch copy so you never break the repo).
   - **Check** — what to look for to know you understood or succeeded.
   - **Line by line** — real code from this repository explained piece by piece, focusing on *why* it exists.
   - **If it didn't work** — common errors or misunderstandings and how to fix them.
   - **Quiz** — 2–4 questions to test your reasoning (answers stay hidden at the very bottom).
3. **Keep the repository read-only.** Do not edit application files while learning. If you want to test an idea, copy a snippet into a separate scratch folder or run a one-off Python command.
4. **Read error messages calmly.** Look for the file name, line number, and the final line describing the cause. Use [troubleshooting.md](troubleshooting.md) when you hit a familiar snag.
5. **Look up unfamiliar words anytime** in [glossary.md](glossary.md).
6. **Keep the big-picture references handy:** [Repository Map](appendices/repository-map.md) and [End-to-End Walkthrough](appendices/end-to-end-walkthrough.md).

---

## Quick jump table (feature → where to read)

| If you want to understand... | Start with |
|---|---|
| How signup, email verification, and login work | [4.3](04-users-and-auth/03-auth-models-and-jwt-claims.md) and [4.4](04-users-and-auth/04-auth-services-views-and-session-quirks.md) |
| How plans, quotas, and upgrades work | [5.1](05-subscriptions-and-api-keys/01-plans-subscriptions-and-quotas.md) and [5.2](05-subscriptions-and-api-keys/02-subscription-services-middleware-and-api.md) |
| How `sk_live_` API keys are stored and checked | [5.3](05-subscriptions-and-api-keys/03-api-keys-model-and-drf-auth.md) and [5.4](05-subscriptions-and-api-keys/04-api-key-lifecycle-and-endpoints.md) |
| How rate limiting and request IDs work | [3.3](03-common-building-blocks/03-permissions-throttling-and-middleware.md) |
| Why `response_ms` saves as `0` and how charts work | [6.1](06-analytics-and-dashboard/01-request-logging-middleware-and-models.md) and [6.2](06-analytics-and-dashboard/02-aggregation-selectors-and-rollups.md) |
| How background emails, Docker, Nginx, and CI work | [2.3](02-config-and-runtime/03-docker-scripts-and-local-run.md), [7.1](07-async-ops-testing-and-capstone/01-celery-tasks-and-email-templates.md), [7.2](07-async-ops-testing-and-capstone/02-production-topology-and-security.md), and [7.3](07-async-ops-testing-and-capstone/03-tests-factories-and-ci.md) |

## The map

| Part | Folder | What you learn | Estimated time |
|---|---|---|---|
| 0 | [00-start-here/](00-start-here/README.md) | How the guide works, local environment status, every feature, and repository layout | ~35 min |
| 1 | [01-foundations/](01-foundations/README.md) | HTTP/JSON APIs, Django/DRF layered architecture, hashing, JWTs, Redis, and Celery | ~60 min |
| 2 | [02-config-and-runtime/](02-config-and-runtime/README.md) | Entrypoints, settings split, URL routing, OpenAPI docs, Docker, scripts, and Makefile | ~70 min |
| 3 | [03-common-building-blocks/](03-common-building-blocks/README.md) | Shared base models, crypto/IP helpers, validators, error envelope, pagination, permissions, throttling, and request-ID middleware | ~80 min |
| 4 | [04-users-and-auth/](04-users-and-auth/README.md) | Custom `User`, manager, admin, RBAC endpoints, verification/reset/session models, JWT claims, auth flows, and session quirks | ~120 min |
| 5 | [05-subscriptions-and-api-keys/](05-subscriptions-and-api-keys/README.md) | Plans, partial unique constraint, quotas, expiry sweep, plan middleware, hashed API keys, DRF auth class, and atomic rotation | ~120 min |
| 6 | [06-analytics-and-dashboard/](06-analytics-and-dashboard/README.md) | Request logging middleware (and its timing bug), `RequestLog` vs `DailyUsage`, aggregation selectors, user and staff dashboard endpoints | ~90 min |
| 7 | [07-async-ops-testing-and-capstone/](07-async-ops-testing-and-capstone/README.md) | Celery tasks, HTML/text email templates, production Docker/Nginx/Sentry/gitleaks, pytest suite and CI, capstone walkthrough and next steps | ~115 min |

**Total estimated time:** about 11.5 hours across 8 parts and 26 lessons.

---

## Verification & limitations note

This guide was written by reading every source file, configuration file, template, script, workflow, and test file in the repository.

- **Checked locally:** Python `3.12.10` is installed in this environment. Guide structure, internal links, verbatim code excerpts, placeholders, and secret patterns are checked with [tools/check_guide.py](tools/check_guide.py) and the skill validator.
- **Not run locally:** `docker`, `pytest`, PostgreSQL, Redis, MailHog, and project Python packages are **not** installed or running in this environment. Every command involving Docker, Django (`manage.py`), Celery, `ruff`, `mypy`, or `pytest` is explicitly marked as predicted from the source code and tests rather than observed live.
- **No secrets copied:** Environment variable names are explained using `.env.example` and settings files. No real credentials or secret keys appear in this guide.

---

## Your checklist

- [ ] Part 0: Start here, feature overview, and project map
- [ ] Part 1: Foundations from basic Python
- [ ] Part 2: Configuration, routing, OpenAPI docs, and Docker runtime
- [ ] Part 3: Shared foundation (`apps/common/`)
- [ ] Part 4: Users and authentication (`apps/users/`, `apps/authentication/`)
- [ ] Part 5: Subscriptions and API keys (`apps/subscriptions/`, `apps/api_keys/`)
- [ ] Part 6: Analytics and dashboard (`apps/analytics/`, `apps/dashboard/`)
- [ ] Part 7: Background jobs, production ops, testing, CI, and capstone
- [ ] Appendix A: [Repository map & evidence ledger](appendices/repository-map.md)
- [ ] Appendix B: [End-to-end request walkthrough](appendices/end-to-end-walkthrough.md)

---

**Next step:** Open **[Part 0 · Start Here](00-start-here/README.md)**.
