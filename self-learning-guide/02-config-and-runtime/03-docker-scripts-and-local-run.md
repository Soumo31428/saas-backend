# 2.3 · Docker, Requirements, and Startup Scripts

**Time:** 25 min · **Before this:** [2.2 · Root URLs and OpenAPI Docs](02-root-urls-and-openapi.md) · **Part:** [Part 2](README.md)

**You will learn:**
- How `requirements/` splits base, development, and production Python packages
- Why `Dockerfile` uses a **multi-stage Docker build** and a non-root `app` user
- How `docker-compose.yml` coordinates PostgreSQL, Redis, MailHog, `web`, `worker`, and `beat`
- What `scripts/entrypoint.sh` and `Makefile` do (and one comment-vs-code gap)

## Read

Even if Docker is not installed on your machine yet, reading these files shows exactly what processes make up the running app:

```text
docker-compose.yml (local dev)
  postgres  (port 5432 <- ${POSTGRES_HOST_PORT})
  redis     (port 6379 <- ${REDIS_HOST_PORT})
  mailhog   (SMTP 1025 <- ${MAILHOG_SMTP_PORT}, Web UI 8025 <- ${MAILHOG_UI_PORT})
  web       (port 8001 <- ${WEB_HOST_PORT})  --RUN_MIGRATIONS=true--> entrypoint.sh -> runserver
  worker    (no port)                         -> celery -A config worker
  beat      (no port)                         -> celery -A config beat (DatabaseScheduler)
```

- **Requirements split**: `requirements/base.txt` pins core packages (`Django==5.0.6`, `djangorestframework==3.15.1`, `celery==5.4.0`, `argon2-cffi==23.1.0`, etc.). Both `development.txt` and `production.txt` start with `-r base.txt` so production never ships test/lint tools like `pytest` or `ruff`, and dev never needs `gunicorn` or `sentry-sdk`.
- **Multi-stage Docker build**: Stage 1 (`builder`) installs C build tools (`build-essential`, `libpq-dev`) to compile packages into `/opt/venv`. Stage 2 (`runtime`) copies *only* `/opt/venv` and the app code into a clean slim image running as an unprivileged user (`app`, UID `1000`)—smaller image, smaller attack surface.
- **Healthchecks + `depends_on`**: `web` waits until `postgres` passes `pg_isready` and `redis` passes `redis-cli ping` (`service_healthy`).
- **MailHog**: a fake **SMTP** (email sending protocol) server that traps outgoing dev emails so you can read verification links at `http://localhost:8025/` without spamming real inboxes.

## Do

Working directory: **repository root**.

1. Read `requirements/base.txt`, `requirements/development.txt`, and `requirements/production.txt`.
2. Read the excerpts of `Dockerfile`, `scripts/entrypoint.sh`, and `docker-compose.yml` below.
3. Read `Makefile` to see the shortcut targets (`make up`, `make migrate`, `make test`, `make lint`).

*(Do **not** run `docker compose up` here unless you have Docker installed and deliberately want to start containers.)*

## Check

You can answer all three:

1. Which container runs `migrate` and `seed_plans` on startup? (`web`, because only `web` sets `RUN_MIGRATIONS: "true"`—preventing races between `web`, `worker`, and `beat`!)
2. What does `docker-compose.yml` do with `.:/app`? It mounts your host folder inside the container so code edits reload immediately during dev.
3. Which `requirements` file gets passed when building the dev image? (`ARG REQUIREMENTS=development`.)

## Line by line

### Piece 1: `Dockerfile` (two-stage build, non-root user)

<!-- source: Dockerfile:18-53 -->
```dockerfile
RUN python -m venv /opt/venv
ENV PATH="/opt/venv/bin:$PATH"

ARG REQUIREMENTS=development
COPY requirements/ /app/requirements/
RUN pip install --upgrade pip && pip install -r /app/requirements/${REQUIREMENTS}.txt

# ----------------------------------------------------------------------------
# Stage 2: runtime — slim image, non-root user, just the venv + code
# ----------------------------------------------------------------------------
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

- **Lines 18–23** · Installs packages into `/opt/venv` inside the builder stage so the whole virtual environment copies cleanly in one line (`COPY --from=builder`).
- **Lines 30–33** · `PYTHONUNBUFFERED=1` ensures logs print immediately instead of sitting in a buffer; `PYTHONDONTWRITEBYTECODE=1` skips writing `.pyc` files inside the container.
- **Lines 35–41** · Installs only the slim runtime PostgreSQL client libraries (no compilers!) and creates a non-root `app` user.
- **Line 49** · `USER app` drops root privileges before running the server or Celery workers.
- **Lines 52–53** · Every container built from this image runs `entrypoint.sh` first, which finishes with `exec "$@"` to hand control to `CMD` (or the override command in `docker-compose.yml`).

### Piece 2: `scripts/entrypoint.sh`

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

- **Line 2 vs lines 5–9** · **Comment-vs-code mismatch:** The comment promises *"Wait for Postgres and Redis"*, yet the script only loops `pg_isready` for Postgres! Redis readiness is handled instead by Compose's healthcheck on `web` (`docker-compose.yml:60-61`).
- **Line 3** · `set -e` exits immediately if any command (like `migrate`) fails, rather than silently booting a broken server.
- **Lines 12–17** · Only runs migrations and `seed_plans` when `RUN_MIGRATIONS=true`.
- **Lines 19–22** · Only runs `collectstatic` when `COLLECT_STATIC=true` (enabled in `docker-compose.prod.yml`).
- **Line 24** · `exec "$@"` replaces the shell process with Django/Gunicorn/Celery so shutdown signals (`SIGTERM`) reach the app directly.

### Piece 3: `docker-compose.yml` (`web`, `worker`, `beat`)

<!-- source: docker-compose.yml:47-92 -->
```yaml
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

  beat:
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
    command: ["celery", "-A", "config", "beat", "--loglevel=info", "--scheduler", "django_celery_beat.schedulers:DatabaseScheduler"]
```

- **Line 58** · `"${WEB_HOST_PORT:-8001}:8001"` uses host port `8001` by default, or whatever you override in `.env`.
- **Lines 59–63** · `condition: service_healthy` waits until healthchecks pass (not just container start). Notice `worker` and `beat` use plain `depends_on` without `condition: service_healthy`, relying on `entrypoint.sh` waiting for Postgres (and note: if `web` hasn't finished migrating yet, `beat` querying `django_celery_beat` tables could briefly retry on a cold DB!).

## If it didn't work

| You see | It means | Fix |
| --- | --- | --- |
| `port is already allocated` on `5432` or `6379` | Another local Postgres/Redis is bound to that port. | Set `POSTGRES_HOST_PORT=5442` or `REDIS_HOST_PORT=6389` in `.env` (no code changes needed). |
| `Makefile` commands fail with `make is not recognized` on Windows | Windows does not ship GNU `make` by default. | Run the `docker compose ...` command shown inside `Makefile` directly in PowerShell. |
| `celery` logs mention missing `django_celery_beat` tables on first boot | `beat` started before `web` finished `migrate`. | Wait for `web` to print migration completion, then restart `beat`. |

## Quiz

1. Why does `Dockerfile` split package installation into a `builder` stage and a `runtime` stage?
2. Why does `docker-compose.yml` set `RUN_MIGRATIONS: "true"` on `web` only, and not on `worker` or `beat`?
3. What does `exec "$@"` at the end of `scripts/entrypoint.sh` do, and why is that better than leaving `sh` as the parent process?

---

**Previous:** [2.2 · Root URLs and OpenAPI Docs](02-root-urls-and-openapi.md) · **Next:** [Part 3 · Shared Foundation](../03-shared-foundation/README.md)

<details><summary>Quiz answers</summary>

1. Compiling Python packages needs heavy build tools (`build-essential`, `libpq-dev`). Copying just the finished `/opt/venv` into a fresh slim runtime image keeps the final image smaller and avoids shipping compilers in production.
2. Running `migrate` simultaneously from three containers on cold start can cause race conditions and table-lock errors. Running it only in `web` guarantees a single migrator.
3. `exec "$@"` replaces the shell process with the actual server/worker command so PID 1 is Django/Gunicorn/Celery and receives stop signals (`SIGTERM`) cleanly when Docker shuts down the container.

</details>
