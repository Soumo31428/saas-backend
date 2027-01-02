# 2.3 · Docker, Scripts, Makefile, and Local Run

**Time:** 25 minutes · **Before this:** [2.2 · Root URLs and OpenAPI docs](02-root-urls-and-openapi.md) · **Part:** [Part 2](README.md)

**You will learn:**
- How the two-stage `Dockerfile` builds a slim, non-root Python 3.12 image.
- How `docker-compose.yml` wires `postgres`, `redis`, `mailhog`, `web`, `worker`, and `beat`.
- What `scripts/entrypoint.sh` runs automatically on container boot.
- How `requirements/*.txt` and `Makefile` organize dependencies and daily commands.

## Read

Think of **Docker Compose** like a shipping crate with six labeled appliances already plugged into a private power strip inside the crate:
1. **`postgres`** (`postgres:16-alpine`) — the database.
2. **`redis`** (`redis:7-alpine`) — cache (`db 0`) and Celery broker (`db 1`).
3. **`mailhog`** (`mailhog/mailhog:latest`) — fake SMTP mailbox for dev; catches emails on port `1025` and shows them in a web UI on port `8025` so you never spam real inboxes.
4. **`web`** — Django dev server on container port `8001` (mapped to host `${WEB_HOST_PORT:-8001}`).
5. **`worker`** — `celery -A config worker --loglevel=info`.
6. **`beat`** — `celery -A config beat ... DatabaseScheduler`.

Where the analogy stops: containers talk to each other over Docker's private DNS using **service names** (`POSTGRES_HOST=postgres`, `REDIS_URL=redis://redis:6379/0`) and **standard internal ports** (`5432`, `6379`). Only your *host laptop* uses `POSTGRES_HOST_PORT`, `REDIS_HOST_PORT`, and `WEB_HOST_PORT` to avoid clashing with other local projects.

### Dependency split (`requirements/`)

| File | Includes | Key packages |
|---|---|---|
| `base.txt` | Core runtime | `Django==5.0.6`, `djangorestframework==3.15.1`, `djangorestframework-simplejwt==5.3.1`, `django-cors-headers`, `django-environ`, `django-filter`, `drf-spectacular`, `psycopg[binary]`, `redis`, `django-redis`, `celery`, `django-celery-beat`, `django-celery-results`, `Pillow`, `argon2-cffi`, `python-dateutil` |
| `development.txt` | `-r base.txt` + dev/test tools | `pytest`, `pytest-django`, `pytest-cov`, `factory-boy`, `ipython`, `django-debug-toolbar`, `ruff`, `mypy`, `django-stubs` |
| `production.txt` | `-r base.txt` + prod tools | `gunicorn==22.0.0`, `sentry-sdk[django]==2.3.1`, `whitenoise==6.6.0` |

Note: `Pillow` is listed in `base.txt` even though no model currently defines an `ImageField` (likely reserved for future avatars), and `django-filter` is configured in `REST_FRAMEWORK` though views are mostly custom `APIView` subclasses.

## Do

1. Read `Dockerfile`, `docker-compose.yml`, `scripts/entrypoint.sh`, and `Makefile` side by side with the excerpts below.
2. **Do not run** `docker compose up` unless you want Docker to download images and start containers. *(Not run locally in this environment because Docker is not installed here.)*
3. Here are the exact commands documented in `README.md` and `Makefile` (predicted from repo files, **not executed locally**):
   - **Docker (recommended):**
     ```bash
     cp .env.example .env
     docker compose up --build
     ```
     Then open `http://localhost:8001/api/docs/` and `http://localhost:8025/` (MailHog).
   - **Common `Makefile` shortcuts:** `make up`, `make down`, `make logs`, `make migrate`, `make seed`, `make test`, `make lint`, `make format`, `make shell`, `make superuser`.
   - **Local Python (without Docker for Django):** create `.venv` with Python 3.12, install `requirements/development.txt`, start Postgres/Redis/MailHog separately, override `POSTGRES_HOST=localhost`, `REDIS_URL=redis://localhost:6379/0`, `CELERY_BROKER_URL=redis://localhost:6379/1`, `EMAIL_HOST=localhost`, then run `migrate`, `seed_plans`, `runserver`, and Celery worker/beat in separate terminals.

## Check

When inspecting the files, confirm:
- Only the `web` service sets `RUN_MIGRATIONS: "true"` in `docker-compose.yml` (preventing `web`, `worker`, and `beat` from racing to run `migrate` simultaneously!).
- `web` waits for `postgres` and `redis` `condition: service_healthy`, while `worker` and `beat` depend on `web`, `redis`, `postgres`.
- `Dockerfile` ends with `USER app` (non-root UID 1000) for container security.

*(Note: `docker compose up --build` and `Makefile` targets were not run locally.)*

## Line by line

### Piece 1 — `Dockerfile` (multi-stage build)

<!-- source: Dockerfile:1-23 -->
```dockerfile
# syntax=docker/dockerfile:1.6
# ----------------------------------------------------------------------------
# Stage 1: builder — installs deps into a virtualenv we can copy out
# ----------------------------------------------------------------------------
FROM python:3.12-slim AS builder

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

RUN apt-get update && apt-get install -y --no-install-recommends \
    build-essential \
    libpq-dev \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app
RUN python -m venv /opt/venv
ENV PATH="/opt/venv/bin:$PATH"

ARG REQUIREMENTS=development
COPY requirements/ /app/requirements/
RUN pip install --upgrade pip && pip install -r /app/requirements/${REQUIREMENTS}.txt
```

- **Lines 5–15:** Stage 1 installs heavy compilers (`build-essential`, `libpq-dev`) only needed to build wheels. `PYTHONUNBUFFERED=1` ensures logs appear immediately in `docker compose logs` instead of sitting in a buffer.
- **Lines 21–23:** `ARG REQUIREMENTS=development` lets the **same** `Dockerfile` build both dev (`development.txt`) and prod (`production.txt`) images! Copying `requirements/` *before* the rest of the repo lets Docker reuse its cached pip layer when only app code changes.

<!-- source: Dockerfile:28-53 -->
```dockerfile
FROM python:3.12-slim AS runtime

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PATH="/opt/venv/bin:$PATH" \
    DJANGO_SETTINGS_MODULE=config.settings.development

RUN apt-get update && apt-get install -y --no-install-recommends \
    libpq5 \
    postgresql-client \
    curl \
    && rm -rf /var/lib/apt/lists/* \
    && addgroup --system --gid 1000 app \
    && adduser --system --uid 1000 --gid 1000 app

COPY --from=builder /opt/venv /opt/venv

WORKDIR /app
COPY --chown=app:app . /app

RUN chmod +x /app/scripts/entrypoint.sh /app/scripts/start-prod.sh
USER app

EXPOSE 8001
ENTRYPOINT ["/app/scripts/entrypoint.sh"]
CMD ["python", "manage.py", "runserver", "0.0.0.0:8001"]
```

- **Lines 29–43:** Stage 2 drops `build-essential` and copies only the runtime PostgreSQL library (`libpq5`), `pg_isready` (`postgresql-client`), and `/opt/venv`. Smaller image = faster pulls and fewer attack tools inside the container.
- **Lines 41–49:** Runs as unprivileged user `app` (UID 1000) instead of `root`.
- **Lines 52–53:** `ENTRYPOINT` always runs `scripts/entrypoint.sh` first, passing `CMD` (or a Compose override like `celery worker`) as `"$@"`.

### Piece 2 — `scripts/entrypoint.sh`

<!-- source: scripts/entrypoint.sh:1-24 -->
```sh
#!/usr/bin/env sh
# Wait for Postgres and Redis, then run migrations and exec the given command.
set -e

echo ">> Waiting for Postgres at ${POSTGRES_HOST}:${POSTGRES_PORT}..."
until pg_isready -h "${POSTGRES_HOST}" -p "${POSTGRES_PORT}" -U "${POSTGRES_USER}" >/dev/null 2>&1; do
  sleep 1
done
echo ">> Postgres is up."

# Only the web container should run migrations to avoid races on cold start.
if [ "${RUN_MIGRATIONS:-false}" = "true" ]; then
  echo ">> Running migrations..."
  python manage.py migrate --noinput
  echo ">> Seeding subscription plans..."
  python manage.py seed_plans
fi

if [ "${COLLECT_STATIC:-false}" = "true" ]; then
  echo ">> Collecting static..."
  python manage.py collectstatic --noinput
fi

exec "$@"
```

- **Line 2 comment note:** Notice the comment says "Wait for Postgres and Redis", though lines 5–9 actually only poll **Postgres** with `pg_isready` (not Redis).
- **Line 3:** `set -e` stops immediately if migrations or `collectstatic` fail instead of booting a broken server.
- **Lines 12–17:** Runs `migrate --noinput` and idempotent `seed_plans` only when `RUN_MIGRATIONS="true"`.
- **Lines 24:** `exec "$@"` replaces the shell process with Django/Gunicorn/Celery as PID 1 so Docker stop signals (`SIGTERM`) reach the app directly.

### Piece 3 — `.dockerignore` & `docker-compose.yml` (`mailhog`, `web`, `worker`)

<!-- source: .dockerignore:1-17 -->
```text
.git
.gitignore
.env
.env.local
__pycache__
*.pyc
.pytest_cache
.coverage
htmlcov
.venv
venv
.idea
.vscode
node_modules
staticfiles
media
README.md
```

- **Lines 3–4:** Because `Dockerfile:46` runs `COPY --chown=app:app . /app`, `.dockerignore` is what keeps your local `.env` secrets, `.git` history, virtualenvs, and cache files out of the container image!

<!-- source: docker-compose.yml:41-78 -->
```yaml
  mailhog:
    image: mailhog/mailhog:latest
    ports:
      - "${MAILHOG_SMTP_PORT:-1025}:1025"   # SMTP
      - "${MAILHOG_UI_PORT:-8025}:8025"   # Web UI

  web:
    build:
      context: .
      args:
        REQUIREMENTS: development
    env_file: .env
    environment:
      RUN_MIGRATIONS: "true"
    volumes:
      - .:/app
    ports:
      - "${WEB_HOST_PORT:-8001}:8001"
    depends_on:
      postgres:
        condition: service_healthy
      redis:
        condition: service_healthy
    command: ["python", "manage.py", "runserver", "0.0.0.0:8001"]

  worker:
    build:
      context: .
      args:
        REQUIREMENTS: development
    env_file: .env
    volumes:
      - .:/app
    depends_on:
      - web
      - redis
      - postgres
    command: ["celery", "-A", "config", "worker", "--loglevel=info"]
```

- **Line 54:** Only `web` runs migrations and `seed_plans` on boot; `worker` and `beat` leave `RUN_MIGRATIONS` unset so three containers don't collide on startup.
- **Lines 55–56 & 72–73:** Mounting `.:/app` lets code edits on your laptop reload inside the container without rebuilding the image.
- **Lines 59–63:** `web` waits until both Postgres and Redis pass their `healthcheck` before starting.

## If it didn't work

| You see | It means | Fix |
|---|---|---|
| Port `5432`, `6379`, or `8001` already allocated | Another local service uses that host port. | Set `POSTGRES_HOST_PORT=5442`, `REDIS_HOST_PORT=6389`, or `WEB_HOST_PORT=8011` in `.env` — internal container ports stay unchanged. |
| Running locally outside Docker fails resolving host `postgres` | `.env` uses Docker service hostnames. | Override `POSTGRES_HOST=localhost`, `REDIS_URL=redis://localhost:6379/0`, `CELERY_BROKER_URL=redis://localhost:6379/1`, and `EMAIL_HOST=localhost` in your shell. |
| `entrypoint.sh` has `\r: command not found` on Windows | Git checked out shell scripts with CRLF line endings instead of LF. | Convert `scripts/entrypoint.sh` and `scripts/start-prod.sh` to LF line endings in a scratch copy (or configure Git `eol=lf`). |

## Quiz

1. Why does `docker-compose.yml` set `RUN_MIGRATIONS: "true"` **only** on `web` and not on `worker` or `beat`?
2. Why does the `Dockerfile` use two stages (`builder` and `runtime`) instead of one?
3. What does `exec "$@"` at the end of `scripts/entrypoint.sh` do, and why is it better than running `"$@"` without `exec`?

---

**Previous:** [2.2 · Root URLs and OpenAPI docs](02-root-urls-and-openapi.md) · **Next:** [Part 3 · Shared Foundation (`apps/common/`)](../03-common-building-blocks/README.md)

<details><summary>Quiz answers</summary>

1. If `web`, `worker`, and `beat` all ran `python manage.py migrate` at the exact same moment on cold start, they could collide and corrupt/fail migration locks.
2. Stage 1 keeps compilers (`build-essential`, `libpq-dev`) out of the final `runtime` image, making the deployed container smaller and lowering its attack surface while keeping the compiled Python virtualenv.
3. `exec "$@"` replaces the `sh` shell process with the actual command (Django, Gunicorn, or Celery) so it becomes PID 1 and receives `SIGTERM`/shutdown signals cleanly from Docker.

</details>
