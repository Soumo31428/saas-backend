# Appendix A · Repository Map

This appendix summarizes the verified architecture, component responsibilities, external boundaries, doc-vs-code discrepancies, and evidence status for `saas-backend-api`.

## High-level architecture

```text
HTTP Client (Browser / curl / SDK)
   |
   v
[ Nginx (prod, port 80) ] --> [ Gunicorn (prod) / runserver (dev), port 8001 ]
                                 |
                                 v
                        Django Middleware Stack (outer -> inner)
                          1. SecurityMiddleware ... XFrameOptionsMiddleware
                          2. RequestIDMiddleware            (tracing ID + contextvar)
                          3. RequestLoggingMiddleware       (access log + _duration_ms*)
                          4. RequestAnalyticsMiddleware     (RequestLog + record_request)
                          5. SubscriptionContextMiddleware  (sets request.subscription*)
                                 |
                                 v
                        config/urls.py  (/health/, /admin/, /api/schema|docs|redoc/, /api/v1/...)
                                 |
                                 v
                        DRF APIView (JWTAuthentication or APIKeyAuthentication,
                                     permissions, throttling, serializers)
                                 |
                                 v
                        Service Layer (business logic, @transaction.atomic)
                         |               |                 |
                         v               v                 v
                     Selectors        Models            Celery (.delay)
                     (ORM reads)   (PostgreSQL 16)    (Redis 7 broker -> worker / beat)
```

Asterisks (`*`) mark real ordering subtleties covered in Parts 3, 5, and 6.

## Component coverage table

Every non-migration source area is assigned to a specific part and lesson.

| Component | Key files | Responsibility | Covered in |
| --- | --- | --- | --- |
| Root docs & config | `README.md`, `.env.example`, `Makefile`, `pyproject.toml`, `pytest.ini`, `.gitleaks.toml`, `.gitignore`, `.dockerignore` | Project overview, env template, task shortcuts, tool configs, secret-scan allowlist | 0.2, 2.3, 7.3 |
| Entry points & settings | `manage.py`, `config/__init__.py`, `config/wsgi.py`, `config/asgi.py`, `config/celery.py`, `config/settings/{base,development,production,test}.py` | Bootstrapping Django/Celery and environment-specific settings | 2.1, 7.2, 7.3 |
| Root routing & OpenAPI | `config/urls.py`, `apps/api_keys/schema.py` | URL dispatch, `/health/`, `/api/v1/` namespaces, Swagger/Redoc schema | 2.2, 5.3 |
| Containers & scripts | `Dockerfile`, `docker-compose.yml`, `docker-compose.prod.yml`, `scripts/entrypoint.sh`, `scripts/start-prod.sh`, `nginx/nginx.conf`, `requirements/*.txt` | Dependency pinning, dev/prod container topologies, Gunicorn and Nginx setup | 2.3, 7.2 |
| Shared foundation | `apps/common/{apps,models,utils,validators,exceptions,exception_handler,responses,pagination,permissions,throttling,middleware}.py` | Base models, crypto helpers, password validator, error/success envelopes, pagination, RBAC, throttling, request ID & logging | 3.1, 3.2, 3.3 |
| Users | `apps/users/{apps,models,managers,signals,selectors,services,serializers,views,urls,admin}.py` | Email-keyed UUID User, role enum, manager, admin, profile & password endpoints | 4.1, 4.2 |
| Authentication | `apps/authentication/{apps,models,tokens,services,serializers,tasks,views,urls}.py` | Verification/reset tokens, sessions, JWT claims, 10 auth endpoints, email tasks | 4.3, 4.4, 7.1 |
| Subscriptions | `apps/subscriptions/{apps,models,selectors,services,middleware,permissions,serializers,views,urls,tasks,admin}.py`, `management/commands/seed_plans.py` | Plans, single-active-sub constraint, usage quotas, expiry sweep, feature gates | 5.1, 5.2, 7.1 |
| API Keys | `apps/api_keys/{apps,models,authentication,schema,services,serializers,views,urls}.py` | Prefixed SHA-256 hashed keys, DRF auth class, create/list/revoke/rotate | 5.3, 5.4 |
| Analytics | `apps/analytics/{apps,models,middleware,selectors,tasks}.py` | Append-only `RequestLog`, `DailyUsage` rollup, aggregation queries, nightly task | 6.1, 6.2, 7.1 |
| Dashboard | `apps/dashboard/{apps,serializers,views,urls}.py` | 5 user-scoped and 3 staff-only read endpoints | 6.3 |
| Email templates | `templates/emails/{base,verification,password_reset}.{html,txt}` | HTML + plaintext email bodies rendered by Celery tasks | 7.1 |
| Tests & CI | `tests/{conftest,factories,test_common,test_authentication,test_subscriptions,test_api_keys,test_dashboard}.py`, `.github/workflows/ci.yml` | Automated checks: lint, migration check, PostgreSQL pytest suite, gitleaks, Docker build | 7.3 |

Intentionally not dissected line by line:
- `apps/*/migrations/*.py` — auto-generated Django schema files created from `models.py` (their existence and purpose are covered in Lesson 1.2 and Part 4–6; migration integrity is checked in CI).
- `project_structure.txt` — static directory listing snapshot at repo root; this guide derives paths from live files instead.
- `docs/screenshots/*.png` — visual screenshots of Swagger UI and Redoc referenced by `README.md`.
- `.agents/`, `.rederive/`, `skills-lock.json` — assistant tooling metadata, not part of the Django application.

## External boundaries

| Dependency | Configured via | Used for | Local run without it? |
| --- | --- | --- | --- |
| PostgreSQL 16 | `POSTGRES_DB`, `POSTGRES_USER`, `POSTGRES_PASSWORD`, `POSTGRES_HOST`, `POSTGRES_PORT` | Primary relational database (`psycopg`) and pytest DB | No (required by `base.py` and `test.py`) |
| Redis 7 | `REDIS_URL`, `CELERY_BROKER_URL` | Cache/throttling bucket backend (`IGNORE_EXCEPTIONS=True`), Celery broker | Tests replace cache with `LocMemCache` and Celery broker with `memory://` |
| SMTP / MailHog | `EMAIL_HOST`, `EMAIL_PORT`, `EMAIL_HOST_USER`, `EMAIL_HOST_PASSWORD`, `EMAIL_USE_TLS`, `DEFAULT_FROM_EMAIL` | Verification & password-reset emails | Tests use `locmem.EmailBackend` |
| Sentry | `SENTRY_DSN` | Production error & trace capture (`production.py` only) | Optional; skipped when empty |

## Docs-vs-code mismatches and subtle behaviors found

All items below were verified directly against inspected source files and are explained calmly in the relevant lessons:

1. **`CELERY_RESULT_BACKEND` env var ignored** (`README.md`, `.env.example` vs `config/settings/base.py:271`): Docs describe a Redis result backend URL, but code hardcodes `CELERY_RESULT_BACKEND = "django-db"` (overridden to `"cache+memory://"` in `test.py`).
2. **Missing `LICENSE` file** (`README.md:5`): The MIT badge links to `LICENSE`, which does not exist at the repository root.
3. **`scripts/entrypoint.sh` waits only for Postgres** (`scripts/entrypoint.sh:2-9`): Comment says "Wait for Postgres and Redis", but only `pg_isready` is executed.
4. **Middleware ordering makes `RequestLog.response_ms` always `0`** (`config/settings/base.py:95-96`, `apps/common/middleware.py:74`, `apps/analytics/middleware.py:58`): `RequestAnalyticsMiddleware` wraps inside `RequestLoggingMiddleware`, so its post-view code runs before `_duration_ms` is assigned.
5. **Dead schema-skip check in analytics middleware** (`apps/analytics/middleware.py:28-33`): Checks `/api/v1/` paths ending in `/schema/`, `/docs/`, or `/redoc/`, which are actually mounted at `/api/schema/`, `/api/docs/`, and `/api/redoc/`.
6. **`SubscriptionContextMiddleware` runs before DRF auth** (`config/settings/base.py:97`, `apps/subscriptions/middleware.py:23-31`, `apps/common/throttling.py:36-40`): Stateless JWT and API-key requests are still `AnonymousUser` during middleware, so `request.subscription` stays `None` and `request.subscription_plan_slug` stays `"free"` for throttling and `HasActiveSubscription`/`HasFeature`.
7. **Dashboard rollup claim vs code** (`README.md` vs `apps/analytics/selectors.py:29-98`): README says dashboard queries hit the rollup rather than raw logs; in code, only `monthly_chart` reads `DailyUsage`, while `usage_summary`, `daily_chart`, and `recent_requests` read `RequestLog`. Also, `README.md` omits the three staff-only `/dashboard/system/...` endpoints.
8. **API-key views docstring vs inherited auth** (`apps/api_keys/views.py:1`): Comment says JWT-only ("not API-key authenticated"), yet none of the views override `authentication_classes`, so they inherit `APIKeyAuthentication` too.
9. **Session lifecycle gaps** (`apps/authentication/views.py`, `apps/authentication/services.py`): `SessionListView` docstring says "active sessions" but returns all sessions (active and revoked); `SessionRevokeView` does not blacklist the refresh token; `RefreshView` rotates tokens without updating `UserSession.refresh_jti` and bypasses the `success()` envelope; `logout()` does not verify the refresh token belongs to `request.user`; `register_user()` enqueues Celery email inside `@transaction.atomic` without `transaction.on_commit()`.
10. **Quota check-then-increment and leap-day edge case** (`apps/subscriptions/services.py:102,124-133`): `F()` prevents lost increments, though concurrent requests right at the limit can both pass the `>= limit` check before updating. Also `start.replace(year=start.year + 50)` raises `ValueError` on Feb 29.
11. **Production static files & TLS** (`docker-compose.prod.yml`, `nginx/nginx.conf:19-22`, `config/settings/production.py:14-25`): `nginx.conf` references `/app/staticfiles/` without a shared volume in `docker-compose.prod.yml`, while `production.py` enables `WhiteNoiseMiddleware`; `SECURE_SSL_REDIRECT = True` requires an upstream TLS terminator sending `X-Forwarded-Proto: https`.
12. **Test naming and gaps** (`tests/test_common.py:31-41`, `config/settings/test.py:55`): `test_404_envelope` actually receives `401` on an unauthenticated `GET` to a `POST`-only endpoint; throttling is disabled in tests; nightly tasks, `rollup_daily_usage`, `MeView`, `ChangePasswordView`, `UserListView`, `RefreshView`, `ResendVerificationView`, `SessionListView`, `SessionRevokeView`, and `APIKeyRevokeView` have no direct tests.

## Evidence status summary

| Category | Status | Notes |
| --- | --- | --- |
| Source files, paths, line ranges | **Verified** | All files listed in the coverage table above were read directly from disk. |
| Local Python runtime | **Verified** | `python --version` returned `Python 3.12.10`. |
| Docker & project packages | **Not verified** | `docker` is not installed; Django/DRF/pytest/Celery are not installed globally. |
| Runtime HTTP responses & pytest output | **Predicted (not run)** | Derived from reading source code and test assertions; no server or test run occurred in this session. |

Back to [Guide Home](../README.md).
