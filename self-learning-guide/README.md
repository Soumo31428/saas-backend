# SaaS Backend API: A Self-Learning Guide

**Start here. Read this page first.**

Welcome! If you know basic Python (variables, functions, dictionaries, classes, imports) and have never worked with a real backend web project before, this course is for you. By the end, you will understand how this repository actually works—from the moment an HTTP request arrives to the moment data is stored in PostgreSQL, queued in Redis/Celery, logged, tested, and packaged for production.

This guide teaches **the code that exists in this repository**, not generic framework tutorials. Where documentation comments disagree with the real code, or where the code has a subtle bug or gap, this guide points it out calmly as a learning moment. It never modifies application files.

## What this project does

This repository (`saas-backend-api`) is a **SaaS Backend API** built with Python 3.12, Django 5, and Django REST Framework (DRF). It provides the server-side engine behind a subscription software product:

- **Users & roles**: Accounts are identified by email address and UUID, with `customer`, `staff`, and `admin` roles (`apps/users/`).
- **Authentication & sessions**: Users register, receive an email verification link, log in to get JWT tokens (short-lived access token + rotatable refresh token), track/revoke sessions, and reset forgotten passwords (`apps/authentication/`).
- **Subscriptions & quotas**: Every user has at most one active subscription (`Free`, `Pro`, or `Enterprise`), backed by a database constraint, per-period request counters, feature flags, and a nightly expiry job (`apps/subscriptions/`).
- **API keys**: Users can generate `sk_live_...` keys for programmatic access. Only a short prefix and a SHA-256 hash are stored; the full key is returned once (`apps/api_keys/`).
- **Analytics & dashboard**: Middleware logs authenticated `/api/v1/` requests, a background job rolls them up into daily summaries, and dashboard endpoints serve per-user and staff-only system metrics (`apps/analytics/`, `apps/dashboard/`).
- **Operations & tests**: Docker Compose bundles PostgreSQL, Redis, MailHog, Django, Celery worker/beat, and (in production) Gunicorn + Nginx. A pytest suite runs against PostgreSQL in GitHub Actions CI.

## How to use this guide

1. **Read in order**, starting at Part 0. Each lesson builds on the concepts introduced before it.
2. **Keep the repository read-only.** Do not edit app files during learning exercises. When an exercise asks you to try a snippet or change, use a separate scratch folder or an interactive shell.
3. **Every lesson uses the same six sections:**
   - **Read** — plain-English explanation, analogy (with where the analogy stops being true), and how the code fits in.
   - **Do** — exact files to inspect, commands to run, or hand-worked tracing steps.
   - **Check** — what to look for to confirm you understood or got the expected result.
   - **Line by line** — real code excerpts (with exact line numbers) explained line by line, focusing on *why* each line exists.
   - **If it didn't work** — common errors or misunderstandings and how to fix them.
   - **Quiz** — short reasoning questions, with answers hidden at the bottom after the navigation links.
4. **Look up unfamiliar terms** in [glossary.md](glossary.md). If a setup or runtime command fails, check [troubleshooting.md](troubleshooting.md).
5. **Keep the big picture handy** with [appendices/repository-map.md](appendices/repository-map.md) (component map + doc-vs-code notes) and [appendices/end-to-end-walkthrough.md](appendices/end-to-end-walkthrough.md) (two real requests traced from start to finish).

## Verification & limitations note

When this guide was generated:

- **Observed on this machine**: Python `3.12.10` is installed, and every code excerpt, file path, line number, and link was read directly from the repository and checked with the skill's verification scripts (`check_guide.py` and `validate_guide.py`).
- **Not installed / not run locally**: `docker` is not installed, and project packages (`Django`, `djangorestframework`, `pytest`, `celery`, etc.) are not installed in the global Python environment. Following safety rules, no packages were installed, no services were started, and no migrations, seed commands, or tests were executed.
- **What that means for you**: Whenever a lesson shows expected command output, HTTP responses, or test results, it is explicitly labeled as **predicted from the source code/tests** (not observed). Once you set up Docker or a virtual environment, you can run those commands yourself and compare!

## The map

| Part | Folder | What you learn | Estimated time |
| --- | --- | --- | --- |
| Part 0 | [00-start-here](00-start-here/README.md) | How the guide works, local setup options, and the top-level project map | about 40 min |
| Part 1 | [01-foundations](01-foundations/README.md) | HTTP APIs & JSON, Django/DRF & layered design, hashing, JWTs, Redis, and Celery | about 1 hr 15 min |
| Part 2 | [02-config-and-runtime](02-config-and-runtime/README.md) | Entry points, split settings, root URL routing, OpenAPI docs, Docker, and startup scripts | about 1 hr 10 min |
| Part 3 | [03-shared-foundation](03-shared-foundation/README.md) | `apps/common/`: base models, crypto helpers, validators, error envelopes, pagination, RBAC, throttling, middleware | about 1 hr 30 min |
| Part 4 | [04-users-and-auth](04-users-and-auth/README.md) | `apps/users/` and `apps/authentication/`: custom User, email verification, JWT claims, password reset, sessions | about 2 hr 15 min |
| Part 5 | [05-subscriptions-and-api-keys](05-subscriptions-and-api-keys/README.md) | `apps/subscriptions/` and `apps/api_keys/`: plans, partial unique constraints, quotas, feature gates, hashed API keys | about 2 hr 5 min |
| Part 6 | [06-analytics-and-dashboard](06-analytics-and-dashboard/README.md) | `apps/analytics/` and `apps/dashboard/`: request logging, daily rollups, chart queries, user vs staff views | about 1 hr 20 min |
| Part 7 | [07-async-ops-testing-and-capstone](07-async-ops-testing-and-capstone/README.md) | Celery email & nightly jobs, production Nginx/Gunicorn setup, pytest suite & CI, and capstone trace | about 2 hr 20 min |

**Total estimated time:** about 12 hours 35 minutes (across 26 short, one-sitting lessons). Take it at your own pace—one or two lessons per day is plenty.

## Reference pages

- [Glossary (A–Z)](glossary.md) — plain-English definitions tagged with the lesson where each term first appears
- [Troubleshooting](troubleshooting.md) — common setup, config, runtime, and testing errors
- [Appendix A: Repository Map](appendices/repository-map.md) — architecture summary, component coverage table, external boundaries, and doc-vs-code mismatches
- [Appendix B: End-to-End Walkthroughs](appendices/end-to-end-walkthrough.md) — complete traces of registration and dashboard API-key requests

## Your checklist

Copy this checklist into your notes to track your progress:

- [ ] Part 0: Orientation and setup (`00-start-here`)
- [ ] Part 1: Web, Django, and security foundations (`01-foundations`)
- [ ] Part 2: Entry points, settings, routing, and Docker (`02-config-and-runtime`)
- [ ] Part 3: Shared foundation in `apps/common/` (`03-shared-foundation`)
- [ ] Part 4: Users and authentication (`04-users-and-auth`)
- [ ] Part 5: Subscriptions and API keys (`05-subscriptions-and-api-keys`)
- [ ] Part 6: Analytics and dashboard (`06-analytics-and-dashboard`)
- [ ] Part 7: Async jobs, production, testing, and capstone (`07-async-ops-testing-and-capstone`)
- [ ] Re-verify guide excerpts after reading (`python self-learning-guide/tools/check_guide.py --project .`)

## Next step

**[Start Part 0 · Orientation and Setup →](00-start-here/README.md)**
