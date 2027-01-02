# 0.2 · Project Map and Features

**Time:** 20 minutes · **Before this:** [0.1 · How this guide works](01-how-this-guide-works.md) · **Part:** [Part 0](README.md)

**You will learn:**
- Every major feature built into `saas-backend-api` and which app owns it.
- What every top-level directory and file is for.
- Which parts of `README.md` and `project_structure.txt` differ from the actual files on disk.

## Read

Imagine a modern apartment building managed by one backend office:
- **Security desk (`authentication/`)** checks ID cards, issues visitor badges (JWTs), verifies email addresses, resets forgotten door codes, and tracks which devices are logged in.
- **Resident directory (`users/`)** stores each resident's email, name, and role (`customer`, `staff`, `admin`).
- **Membership office (`subscriptions/`)** tracks whether you are on `Free`, `Pro`, or `Enterprise`, enforces one active membership at a time, counts monthly API calls against your quota, and expires past-due plans nightly.
- **Spare-key vault (`api_keys/`)** lets residents mint `sk_live_...` keys for automated scripts, hides the key forever after creation (stores only a hash), enforces plan key caps, and rotates keys safely.
- **Lobby logbook (`analytics/`)** writes one line per API call into `RequestLog` and rolls yesterday's counts into `DailyUsage`.
- **Management display (`dashboard/`)** reads those logs and rollups to show charts and summaries—one set for yourself, one staff-only set for the whole building.
- **Building rules & utilities (`common/`)** provides ID stamps on every request, consistent error messages, standard pagination, rate throttling, and crypto helpers.

Where does the analogy stop? Unlike a physical building, every single HTTP request passes through **all** layers inside milliseconds in a strict Python call stack, and small ordering mistakes in middleware or authentication affect every tenant at once.

### Complete feature inventory

| Feature | How it works (high level) | Primary files | Part |
|---|---|---|---|
| Signup + Free plan auto-enroll | Creates `User`, enrolls in `Free` plan in one DB transaction, hashes a verification token, queues email via Celery | `apps/authentication/services.py`, `apps/users/services.py`, `apps/subscriptions/services.py` | 4 & 5 |
| Email verification + resend | One-shot SHA-256 hashed token with 24-hour TTL; marks `is_verified = True`; resend stays silent for unknown emails | `apps/authentication/models.py`, `services.py`, `views.py` | 4 |
| JWT login, refresh rotation & logout | Issues access (15 min) + refresh (7 days) tokens enriched with `email`, `role`, `is_verified`, `plan`; rejects unverified users; tracks `UserSession`; blacklists refresh on logout | `apps/authentication/tokens.py`, `services.py`, `views.py` | 4 |
| Password reset & change | Silent reset request (1-hour TTL hashed token), invalidates other outstanding reset tokens on confirm; authenticated password change checks current password | `apps/authentication/services.py`, `apps/users/services.py` | 4 |
| Active sessions | Lists user sessions (`is_active` computed) and lets user revoke their own session | `apps/authentication/models.py`, `views.py` | 4 |
| User profile & RBAC | `GET/PATCH /users/me/` for current user; `GET /users/` paginated for `staff`/`admin` only | `apps/users/views.py`, `apps/common/permissions.py` | 4 |
| Subscription plans & seeding | `Plan` model with JSON `features` flags; idempotent `seed_plans` command seeds Free (`$0`, 1,000 req, 1 key), Pro (`$29`, 100,000 req, 10 keys), Enterprise (`$299`, unlimited, 100 keys) | `apps/subscriptions/models.py`, `management/commands/seed_plans.py` | 5 |
| Subscribe / upgrade / downgrade / cancel | Cancels previous active row and creates new active row atomically; PostgreSQL partial unique constraint prevents two active rows | `apps/subscriptions/models.py`, `services.py`, `views.py` | 5 |
| Usage quota accounting | `UsageQuota` row per billing period; atomic `F("requests_used") + 1` update; raises `QuotaExceeded` (HTTP 429) in service | `apps/subscriptions/models.py`, `services.py` | 5 |
| Plan expiry sweep | Celery task finds `active` rows where `expires_at <= now`, marks `expired`, re-enrolls in `Free` | `apps/subscriptions/services.py`, `tasks.py` | 5 & 7 |
| Feature & subscription gates | `HasActiveSubscription` and `HasFeature.with_key(...)` permission classes reading `request.subscription` | `apps/subscriptions/permissions.py`, `middleware.py` | 5 |
| Hashed API keys & rotation | `sk_live_` + 32 random URL-safe bytes; stores 12-char prefix + SHA-256 hash; plaintext shown once; atomic `rotate` with `select_for_update()` | `apps/api_keys/models.py`, `services.py`, `views.py` | 5 |
| Dual authentication | Accepts `Authorization: Bearer <jwt>` or `X-API-Key: <key>` (or `Authorization: Api-Key <key>`) | `config/settings/base.py`, `apps/api_keys/authentication.py` | 2 & 5 |
| Plan-scoped rate throttling | `PlanScopedUserThrottle` uses Redis cache buckets `plan_free` (60/min), `plan_pro` (600/min), `plan_enterprise` (6000/min), `anon` (30/min) | `apps/common/throttling.py`, `config/settings/base.py` | 3 |
| Request tracing & logging | `X-Request-ID` header + `contextvars` log filter so every log line shares `req=<id>` | `apps/common/middleware.py`, `config/settings/base.py` | 3 |
| Uniform error envelope | All DRF errors return `{"error": {"code", "message", "details"}}` | `apps/common/exceptions.py`, `exception_handler.py` | 3 |
| Request audit log & daily rollup | `RequestAnalyticsMiddleware` logs `/api/v1/` calls into `RequestLog`; Celery task rolls yesterday into `DailyUsage` | `apps/analytics/models.py`, `middleware.py`, `selectors.py`, `tasks.py` | 6 & 7 |
| User & staff dashboards | 5 user-scoped endpoints + 3 staff-only `/system/` endpoints for overview, summary, daily/monthly charts, recent requests | `apps/dashboard/views.py`, `urls.py`, `serializers.py` | 6 |
| OpenAPI 3 docs & health check | `/api/schema/`, `/api/docs/` (Swagger), `/api/redoc/` (Redoc), `/health/` liveness JSON | `config/urls.py`, `apps/api_keys/schema.py` | 2 & 5 |
| Email templates | HTML base layout + verification and password-reset HTML and plaintext templates | `templates/emails/` | 7 |
| Docker, Nginx, Sentry & CI | Dev + prod Docker Compose, multi-stage non-root `Dockerfile`, Gunicorn, Nginx, gitleaks, GitHub Actions (5 jobs) | `Dockerfile`, `docker-compose*.yml`, `nginx/`, `scripts/`, `.github/workflows/ci.yml` | 2 & 7 |

### Top-level folders

| Path | Responsibility |
|---|---|
| `apps/` | Seven Django apps, one folder per job (for example, `users`, `subscriptions`, `api_keys`). |
| `config/` | Django project package: settings split (`base`, `development`, `production`, `test`), URLs, Celery app, WSGI/ASGI entrypoints. |
| `requirements/` | Split pip dependency files: `base.txt`, `development.txt`, `production.txt`. |
| `scripts/` | Container shell scripts: `entrypoint.sh` (waits for Postgres, migrates, seeds plans) and `start-prod.sh` (starts Gunicorn). |
| `templates/emails/` | Django email templates (`base.html`, `verification.{html,txt}`, `password_reset.{html,txt}`). |
| `nginx/` | Reverse proxy config (`nginx.conf`) for production Compose. |
| `tests/` | `pytest` suite (`conftest.py`, `factories.py`, and 5 test modules). |
| `docs/screenshots/` | Swagger UI and Redoc PNG screenshots embedded in `README.md`. |
| `.github/workflows/` | GitHub Actions CI definition (`ci.yml`). |
| `.dockerignore` | Tells Docker which local files (like `.env` and `.git`) to leave out when building the container image. |

### Documentation vs actual repository (real differences found!)

Keep an eye out for these as you read the course:
- **`project_structure.txt` is outdated:** It lists `apps/users/permissions.py`, `apps/analytics/services.py`, and `static/`, none of which exist on disk. It omits `apps/api_keys/schema.py`, `templates/emails/*.txt`, `tests/test_common.py`, `.github/workflows/ci.yml`, `Makefile`, and `docs/screenshots/`.
- **`README.md` misses staff dashboard endpoints:** `apps/dashboard/urls.py` exposes `/dashboard/system/overview/`, `/dashboard/system/usage/daily/`, and `/dashboard/system/usage/monthly/`, which are not listed in `README.md`'s API tour.
- **`README.md` claims dashboard queries hit `DailyUsage`:** In `apps/analytics/selectors.py`, only `monthly_chart()` reads `DailyUsage`. `usage_summary()`, `daily_chart()`, and `recent_requests()` still query raw `RequestLog`.
- **Missing `LICENSE` file:** `README.md` links to `LICENSE` on line 5, but no `LICENSE` file exists in the repository root.
- **Extra `apps/*/migrations/` files:** Each app with models (`users`, `authentication`, `subscriptions`, `api_keys`, `analytics`) has Django-generated `migrations/0001_initial.py` (and `0002_initial.py` for foreign keys/constraints). `common` and `dashboard` have no database models or migrations.

## Do

1. From the repo root, list all Python files under `apps/` to see the real layout with your own eyes (PowerShell):

```powershell
Get-ChildItem -Path apps -Recurse -Filter "*.py" | Where-Object { $_.FullName -notmatch 'migrations' } | Select-Object -ExpandProperty FullName
```

2. Inspect `config/settings/base.py` lines 69–80 (below) to confirm all seven local apps registered in Django.

## Check

You should see the seven folders under `apps/`: `analytics`, `api_keys`, `authentication`, `common`, `dashboard`, `subscriptions`, and `users`. Look for `apps/api_keys/schema.py` (which `project_structure.txt` forgot) and verify `apps/analytics/services.py` is absent.

## Line by line

<!-- source: config/settings/base.py:69-79 -->
```python
LOCAL_APPS = [
    "apps.common",
    "apps.users",
    "apps.authentication",
    "apps.subscriptions",
    "apps.api_keys",
    "apps.analytics",
    "apps.dashboard",
]

INSTALLED_APPS = DJANGO_APPS + THIRD_PARTY_APPS + LOCAL_APPS
```

- **Lines 69–77:** `LOCAL_APPS` lists all seven app folders Django loads when it starts. Putting `apps.common` first makes it clear that the other apps depend on it.
- **Line 79:** Joins Django's built-in apps, third-party packages, and this project's apps into one list. If you forget to add a new app here, Django skips its models, migrations, admin pages, and startup hooks (like `apps/api_keys/apps.py` registering API-key docs).

## If it didn't work

| You see | It means | Fix |
|---|---|---|
| PowerShell shows `apps/users/permissions.py` missing | That's expected! `project_structure.txt` is stale. | Rely on the live directory tree and [appendices/repository-map.md](../appendices/repository-map.md). |
| You wonder where `apps/dashboard/models.py` is | `dashboard` owns no tables of its own. | It composes data read from `users`, `subscriptions`, `api_keys`, and `analytics`. |
| `Get-ChildItem` fails with "cannot find path 'apps'" | Your shell is not inside the repository root. | Run `cd` into the `saas-backend-api` directory first. |

## Quiz

1. Which two apps inside `apps/` have **no** database models of their own? Why?
2. Which three staff-only endpoints exist in code even though `README.md`'s API tour leaves them out?
3. What happens if someone creates a new app folder under `apps/` with a `models.py` file, but forgets to add it to `LOCAL_APPS` in `config/settings/base.py`?

---

**Previous:** [0.1 · How this guide works](01-how-this-guide-works.md) · **Next:** [Part 1 · Foundations](../01-foundations/README.md)

<details><summary>Quiz answers</summary>

1. `apps/common` (provides abstract base classes like `BaseModel`, which create no tables of their own, plus helpers/middleware/exceptions) and `apps/dashboard` (read-only composition layer that queries `users`, `subscriptions`, `api_keys`, and `analytics`).
2. `/api/v1/dashboard/system/overview/`, `/api/v1/dashboard/system/usage/daily/`, and `/api/v1/dashboard/system/usage/monthly/`.
3. Django does not register the app, so `makemigrations`, `migrate`, admin registrations, and its `AppConfig.ready()` hook will ignore it completely.

</details>
