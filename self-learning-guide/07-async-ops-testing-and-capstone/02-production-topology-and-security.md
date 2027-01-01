# 7.2 · Production Topology and Security

**Time:** 30 min · **Before this:** [7.1 · Celery Tasks and Email Templates](01-celery-tasks-and-email-templates.md) · **Part:** [Part 7](README.md)

**You will learn:**
- How **Nginx**, **Gunicorn**, **WhiteNoise**, and **Sentry** fit together in production
- Which HTTPS/cookie/HSTS security flags `config/settings/production.py` enables
- Two real production deployment caveats in `docker-compose.prod.yml` and `nginx/nginx.conf`

## Read

Django's built-in `runserver` is single-threaded and strictly for development. Production replaces it with a classic three-layer stack:

```text
Internet / Load Balancer (TLS termination -> X-Forwarded-Proto: https)
   |
   v
[ nginx:1.27-alpine ]  (port 80, max body 10M, forwards proxy headers)
   |
   v
[ Gunicorn (gthread) ] (port 8001, 4 workers x 2 threads = 8 concurrent requests)
   |
   +--> PostgreSQL 16 (data)
   +--> Redis 7 (cache/broker)  <-- Celery worker (--concurrency=4) + beat
   +--> Sentry (optional error capture when SENTRY_DSN is set)
```

- **Nginx** (**reverse proxy**): faces the client, enforces `client_max_body_size 10M`, sets `Host`, `X-Real-IP`, `X-Forwarded-For`, and `X-Forwarded-Proto`, and forwards traffic to `web:8001` (`expose: "8001"`, not publicly published on the host!).
- **Gunicorn**: production WSGI server running multiple worker processes (`GUNICORN_WORKERS`, default `4`) with threads (`GUNICORN_THREADS`, default `2`) via `scripts/start-prod.sh`.
- **WhiteNoise**: middleware serving compressed static files directly from Gunicorn (used for Django admin / Swagger assets).
- **HSTS** (HTTP Strict Transport Security): tells browsers *"only ever talk to this domain over HTTPS for the next 1 year"*.

### Two real deployment caveats to spot before going live!

1. **TLS redirect loop risk (`production.py:15` vs `nginx/nginx.conf:6`)**: `production.py` sets `SECURE_SSL_REDIRECT = True`, `SESSION_COOKIE_SECURE = True`, and `CSRF_COOKIE_SECURE = True`, trusting `HTTP_X_FORWARDED_PROTO == "https"`. However, `nginx/nginx.conf` only listens on plain HTTP port `80` and forwards `$scheme` (`"http"`). That works **only** behind an upstream load balancer/CDN terminating TLS and rewriting `X-Forwarded-Proto: https`; running `docker-compose.prod.yml` bare on `http://localhost` will redirect forever to `https://`!
2. **Static files volume mismatch (`nginx/nginx.conf:19-23` vs `docker-compose.prod.yml`)**: `web` runs `collectstatic` into `/app/staticfiles/`, and `nginx.conf` declares `alias /app/staticfiles/;`, **yet `docker-compose.prod.yml` does not share a volume for `/app/staticfiles/` between `web` and `nginx`!** So `/static/...` requests hitting Nginx would 404 unless either a shared static volume is mounted or Nginx proxies `/static/` through to Gunicorn + WhiteNoise.
3. Also note `docker-compose.prod.yml` has no `healthcheck:` blocks on `postgres`/`redis` (unlike `docker-compose.yml`), though `entrypoint.sh` still waits for `pg_isready`.

## Do

1. Read `config/settings/production.py`, `scripts/start-prod.sh`, and `nginx/nginx.conf` below.
2. Open `docker-compose.prod.yml` and compare `web` / `nginx` volumes with `docker-compose.yml`.
3. Check the `send_default_pii=False` flag on `sentry_sdk.init(...)`—why is that a good default?

## Check

- `send_default_pii=False` stops Sentry from automatically attaching personally identifiable info (emails, cookies, IP addresses, request bodies) to error reports.
- `restart: unless-stopped` on every prod service ensures crashed containers recover automatically after failures or host reboots.

## Line by line

### Piece 1: `config/settings/production.py`

<!-- source: config/settings/production.py:1-36 -->
```python
"""Production settings: security-hardened, Sentry-integrated, behind a TLS-terminating proxy."""
from __future__ import annotations

import sentry_sdk
from sentry_sdk.integrations.celery import CeleryIntegration
from sentry_sdk.integrations.django import DjangoIntegration

from .base import *  # noqa: F401,F403
from .base import env

DEBUG = False

# Trust the X-Forwarded-Proto header from the reverse proxy (Nginx/ALB)
SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
SECURE_SSL_REDIRECT = True
SECURE_HSTS_SECONDS = 60 * 60 * 24 * 365  # 1 year
SECURE_HSTS_INCLUDE_SUBDOMAINS = True
SECURE_HSTS_PRELOAD = True
SESSION_COOKIE_SECURE = True
CSRF_COOKIE_SECURE = True
SECURE_REFERRER_POLICY = "strict-origin-when-cross-origin"

# Whitenoise for static files behind gunicorn
MIDDLEWARE.insert(1, "whitenoise.middleware.WhiteNoiseMiddleware")  # noqa: F405
STATICFILES_STORAGE = "whitenoise.storage.CompressedManifestStaticFilesStorage"

# Sentry
SENTRY_DSN = env("SENTRY_DSN", default="")
if SENTRY_DSN:
    sentry_sdk.init(
        dsn=SENTRY_DSN,
        integrations=[DjangoIntegration(), CeleryIntegration()],
        traces_sample_rate=0.1,
        send_default_pii=False,
        environment="production",
    )
```

- **Line 14** · Tells Django to treat a request as HTTPS when the trusted proxy sets `X-Forwarded-Proto: https`.
- **Line 24** · Inserts `WhiteNoiseMiddleware` right after `SecurityMiddleware` (index `1`) so static files are served early without traversing session/auth/analytics middleware.
- **Lines 28–36** · Initializes Sentry *only* when `SENTRY_DSN` is non-empty, capturing both Django and Celery errors and sampling 10% of performance traces (`0.1`).

### Piece 2: `scripts/start-prod.sh` & `nginx/nginx.conf`

<!-- source: scripts/start-prod.sh:1-11 -->
```sh
#!/usr/bin/env sh
set -e
exec gunicorn config.wsgi:application \
  --bind 0.0.0.0:8001 \
  --workers "${GUNICORN_WORKERS:-4}" \
  --threads "${GUNICORN_THREADS:-2}" \
  --worker-class gthread \
  --timeout 60 \
  --access-logfile - \
  --error-logfile - \
  --log-level info
```

- **Lines 9–10** · Sends access and error logs to stdout/stderr (`-`) so Docker collects them cleanly.

<!-- source: nginx/nginx.conf:1-33 -->
```nginx
upstream django {
    server web:8001;
}

server {
    listen 80;
    server_name _;

    client_max_body_size 10M;

    # Forwarded headers (Django reads SECURE_PROXY_SSL_HEADER)
    proxy_set_header Host $host;
    proxy_set_header X-Real-IP $remote_addr;
    proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
    proxy_set_header X-Forwarded-Proto $scheme;
    proxy_redirect off;

    location /static/ {
        alias /app/staticfiles/;
        expires 30d;
        access_log off;
    }

    location /media/ {
        alias /app/media/;
        expires 7d;
    }

    location / {
        proxy_pass http://django;
        proxy_read_timeout 60s;
    }
}
```

- **Lines 19–22** · Expects `/app/staticfiles/` to exist inside the `nginx` container—missing a shared volume in `docker-compose.prod.yml`!
- **Line 31** · Matches Gunicorn's `--timeout 60` (`proxy_read_timeout 60s`).

## If it didn't work

| You see | It means | Fix |
| --- | --- | --- |
| Infinite `301` redirect to `https://` when testing prod Compose locally | `SECURE_SSL_REDIRECT=True` sees `X-Forwarded-Proto: http` from `nginx`. | Put TLS termination in front (or disable SSL redirect only in a local staging test override). |
| `/static/admin/...` returns `404` through Nginx | `/app/staticfiles/` is not mounted into the `nginx` container in `docker-compose.prod.yml`. | Share a named volume between `web` and `nginx`, or proxy `/static/` to Gunicorn/WhiteNoise. |

## Quiz

1. Why does `docker-compose.prod.yml` use `expose: ["8001"]` on `web` instead of `ports: ["8001:8001"]`?
2. Why does `production.py` insert `WhiteNoiseMiddleware` at index `1` instead of appending it at the end of `MIDDLEWARE`?
3. What happens to `/static/...` requests in `docker-compose.prod.yml` as currently written?

---

**Previous:** [7.1 · Celery Tasks and Email Templates](01-celery-tasks-and-email-templates.md) · **Next:** [7.3 · Tests, Factories, and CI Pipeline](03-tests-factories-and-ci.md)

<details><summary>Quiz answers</summary>

1. `expose` keeps port `8001` reachable only inside Docker's internal network (so only `nginx` can reach Gunicorn). External traffic enters exclusively through `nginx` on port `80`.
2. Index `1` puts WhiteNoise right after `SecurityMiddleware` so static asset requests return immediately without running session, CSRF, auth, or analytics middleware.
3. `nginx/nginx.conf` serves `/static/` from `/app/staticfiles/` directly, but `docker-compose.prod.yml` does not mount a shared `staticfiles` volume into `nginx`, so those requests will 404 unless the volume or proxy config is added.

</details>
