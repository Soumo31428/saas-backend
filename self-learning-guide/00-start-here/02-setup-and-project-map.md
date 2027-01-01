# 0.2 · Setup and Project Map

**Time:** 25 min · **Before this:** [0.1 · How This Guide Works](01-how-this-guide-works.md) · **Part:** [Part 0](README.md)

**You will learn:**
- What lives in each top-level folder of the repository
- Which tools are installed locally on this machine right now
- The difference between the Docker setup and the local Python setup described in `README.md`
- What **environment variables** `.env.example` defines (names and purpose only, no real secrets)

## Read

Before you read individual Python files, you need a map of the top-level folders and a clear picture of what you can actually run on your computer today.

### Top-level repository layout

| Path | Role in this project |
| --- | --- |
| `apps/` | Seven Django apps holding business logic: `common`, `users`, `authentication`, `subscriptions`, `api_keys`, `analytics`, `dashboard` |
| `config/` | Project-wide wiring: `settings/` split by environment, `urls.py`, `celery.py`, `wsgi.py`, `asgi.py` |
| `requirements/` | Pinned Python dependency lists: `base.txt`, `development.txt`, `production.txt` |
| `scripts/` | Shell scripts run inside containers: `entrypoint.sh`, `start-prod.sh` |
| `templates/emails/` | HTML and plaintext email templates for verification and password reset |
| `tests/` | Automated `pytest` test suite and `factory-boy` factories |
| `nginx/` | Reverse-proxy config (`nginx.conf`) used in production Compose |
| `.github/workflows/` | Automated GitHub Actions CI pipeline (`ci.yml`) |
| `docs/screenshots/` | Screenshots of Swagger UI and Redoc linked from `README.md` |
| `manage.py` | Django's command-line launcher (`runserver`, `migrate`, `seed_plans`, etc.) |
| `Dockerfile`, `docker-compose*.yml` | Container image build and local/production multi-service stacks |
| `Makefile` | Short aliases for common `docker compose` commands |
| `pyproject.toml`, `pytest.ini` | Config for `ruff` linter, `mypy` type checker, and `pytest` |
| `.env.example` | Template listing required **environment variables** (external settings injected at runtime) |

### What is an environment variable?

An **environment variable** is a named setting passed into a program from outside its Python source code (like a sticky note handed to a chef before cooking: "use stove #2", "today's DB host is `localhost`"). Storing settings outside code lets the same codebase run safely in development, tests, and production without hardcoding passwords or hostnames.

### Two ways to run this project (from `README.md`)

1. **Docker Compose (recommended by `README.md`)**: Starts PostgreSQL 16, Redis 7, MailHog, Django (`web`), Celery `worker`, and Celery `beat` together. You copy `.env.example` to `.env` and run `docker compose up --build`.
2. **Local Python + virtual environment (`.venv`)**: Creates an isolated Python folder (a **virtual environment** so project packages do not clash with global Python), installs `requirements/development.txt`, and still expects PostgreSQL, Redis, and MailHog running separately on `localhost`.

> **Important status on this machine (observed):**
> - Python `3.12.10` is installed.
> - `docker` is **not** installed (`CommandNotFoundException`).
> - `Django`, `djangorestframework`, `pytest`, and `celery` are **not** installed globally.
> - You can still complete the entire guide using static code reading and hand-tracing—and install Docker or a `.venv` whenever you are ready to run live commands.

## Do

Working directory: **repository root** (`saas-backend-api/`).

1. Run these safe read-only commands in PowerShell to inspect top-level items and your local tool versions:

```powershell
Get-ChildItem -Name
python --version
docker --version
```

2. Open `manage.py` and `.env.example` in your editor (read-only—do **not** copy `.env.example` to `.env` unless you are setting up the app to run).
3. Inspect the variable names and port mappings in `.env.example` (below in **Line by line**).

## Check

- **Observed on this machine**: `python --version` prints `Python 3.12.10`.
- **Observed on this machine**: `docker --version` fails with `The term 'docker' is not recognized...` until Docker is installed.
- `Get-ChildItem -Name` includes `apps`, `config`, `requirements`, `scripts`, `templates`, `tests`, `nginx`, `manage.py`, `Dockerfile`, `docker-compose.yml`, and `README.md`.

## Line by line

### Piece 1: `manage.py` (the CLI entry point)

<!-- source: manage.py:1-21 -->
```python
#!/usr/bin/env python
"""Django management entrypoint."""
from __future__ import annotations

import os
import sys


def main() -> None:
    os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings.development")
    try:
        from django.core.management import execute_from_command_line
    except ImportError as exc:
        raise ImportError(
            "Couldn't import Django. Is it installed and on PYTHONPATH?"
        ) from exc
    execute_from_command_line(sys.argv)


if __name__ == "__main__":
    main()
```

- **Line 3** · `from __future__ import annotations` lets Python read modern type hints cleanly without evaluating them immediately.
- **Line 10** · `os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings.development")` tells Django which settings module to load *only if* you have not already chosen one in your shell (for instance, `pytest.ini` overrides this to `config.settings.test`).
- **Lines 11–16** · Imports Django's command runner lazily and prints a friendly message if your virtual environment or Docker container is not active.
- **Line 17** · Passes command-line arguments (`sys.argv`, such as `["manage.py", "migrate"]`) straight to Django.

### Piece 2: `.env.example` (configuration names and defaults)

<!-- source: .env.example:1-47 -->
```ini
# Django
DJANGO_SETTINGS_MODULE=config.settings.development
DJANGO_SECRET_KEY=change-me-to-a-long-random-string-in-production
DJANGO_DEBUG=True
DJANGO_ALLOWED_HOSTS=localhost,127.0.0.1,0.0.0.0

# Database
POSTGRES_DB=saas_db
POSTGRES_USER=saas_user
POSTGRES_PASSWORD=saas_password
POSTGRES_HOST=postgres
POSTGRES_PORT=5432

# Redis
REDIS_URL=redis://redis:6379/0
CELERY_BROKER_URL=redis://redis:6379/1
CELERY_RESULT_BACKEND=redis://redis:6379/2

# JWT
JWT_ACCESS_TOKEN_LIFETIME_MINUTES=15
JWT_REFRESH_TOKEN_LIFETIME_DAYS=7

# Email (use Mailhog / Mailtrap in dev, real SMTP in prod)
EMAIL_HOST=mailhog
EMAIL_PORT=1025
EMAIL_HOST_USER=
EMAIL_HOST_PASSWORD=
EMAIL_USE_TLS=False
DEFAULT_FROM_EMAIL=no-reply@example.com

# Frontend
FRONTEND_URL=http://localhost:3000

# CORS
CORS_ALLOWED_ORIGINS=http://localhost:3000,http://127.0.0.1:3000

# Sentry (production)
SENTRY_DSN=

# Host port mappings for docker compose. Change these if the default ports
# are already in use on your machine; containers always use the standard
# ports internally, so nothing else needs to change.
POSTGRES_HOST_PORT=5432
REDIS_HOST_PORT=6379
WEB_HOST_PORT=8001
MAILHOG_SMTP_PORT=1025
MAILHOG_UI_PORT=8025
```

- **Lines 1–5** · Core Django flags. `DJANGO_SECRET_KEY` signs tokens and sessions—always replace the placeholder with a long random value outside local dev.
- **Lines 7–12** · PostgreSQL settings. Notice `POSTGRES_HOST=postgres`: that hostname works *inside* Docker Compose because the database container is named `postgres`. For a non-Docker local run, `README.md` instructs you to override it to `localhost`.
- **Lines 14–17** · Redis URLs use three separate database numbers (`/0` cache, `/1` Celery broker, `/2` result backend). Watch out in Lesson 2.1: `config/settings/base.py` actually overrides `CELERY_RESULT_BACKEND` to `"django-db"` and ignores line 17!
- **Lines 19–21** · Token lifetimes: 15 minutes for access tokens, 7 days for refresh tokens.
- **Lines 23–29** · Email server settings (`mailhog` catches emails locally in a web inbox instead of mailing real people).
- **Lines 31–38** · `FRONTEND_URL` builds links inside emails; `CORS_ALLOWED_ORIGINS` lists browser origins allowed to call this API; `SENTRY_DSN` is optional error monitoring for production.
- **Lines 40–47** · Host-side Docker port mappings so you can avoid port conflicts without touching internal container ports.

> **Note on `LICENSE`:** `README.md` displays an MIT license badge linking to `LICENSE`, though there is currently no `LICENSE` file in the repository root.

## If it didn't work

| You see | It means | Fix |
| --- | --- | --- |
| `docker : The term 'docker' is not recognized` | Docker is not installed on this machine. | Normal right now—keep reading statically, or install Docker Desktop later to run `docker compose up --build`. |
| `Couldn't import Django` when running `python manage.py check` | Packages from `requirements/development.txt` are not installed in this Python interpreter. | Expected if you have not created a `.venv` or used Docker yet. |
| `ls` behaves differently or flags fail in Windows PowerShell | PowerShell uses `Get-ChildItem` instead of POSIX flags. | Use `Get-ChildItem -Name` on Windows PowerShell. |

## Quiz

1. Why does `manage.py` use `os.environ.setdefault(...)` instead of `os.environ[...] = ...`?
2. Why does `.env.example` set `POSTGRES_HOST=postgres` instead of `localhost`?
3. Looking at `.env.example` lines 15–17, what are the three Redis URLs intended to separate—and which one does `config/settings/base.py` actually ignore (we will confirm in Lesson 2.1)?

---

**Previous:** [0.1 · How This Guide Works](01-how-this-guide-works.md) · **Next:** [Part 1 · Foundations](../01-foundations/README.md)

<details><summary>Quiz answers</summary>

1. `setdefault` supplies a default (`config.settings.development`) only when `DJANGO_SETTINGS_MODULE` is not already set. That lets `pytest.ini`, production containers, or your shell pick `config.settings.test` or `config.settings.production` without editing `manage.py`.
2. Inside Docker Compose, containers find each other by service name (`postgres`, `redis`, `mailhog`) over the Compose network. `localhost` inside the `web` container would point to `web` itself, not the database container.
3. `/0` is for caching/throttling, `/1` is for Celery's job queue (broker), and `/2` is listed for Celery's result backend. However, `config/settings/base.py` hardcodes `CELERY_RESULT_BACKEND = "django-db"`, ignoring that env var.

</details>
