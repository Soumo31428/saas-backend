# 7.2 · Production Topology and Security

**Time:** 25 minutes · **Before this:** [7.1 · Celery tasks and email templates](01-celery-tasks-and-email-templates.md) · **Part:** [Part 7](README.md)

**You will learn:**
- How `docker-compose.prod.yml`, `scripts/start-prod.sh`, `nginx/nginx.conf`, and `config/settings/production.py` fit together.
- Why Nginx + Gunicorn replace Django's dev `runserver`.
- Two subtle deployment gotchas in the prod Compose + Nginx setup (TLS redirect loop & static file volume!).
- How `.gitleaks.toml` protects against leaked secrets in Git without flagging one deliberately fake test key.

## Read

In development (`docker-compose.yml`), Django's built-in `runserver` handles one user comfortably—**never** use `runserver` in production. In production (`docker-compose.prod.yml`):

```text
Internet ──► Nginx (port 80) ──► Gunicorn (web:8001, 4 workers x 2 gthreads) ──► PostgreSQL 16
                                         │
                                         ├──► Redis 7 ◄── Celery worker (concurrency=4)
                                         │            ◄── Celery beat (DatabaseScheduler)
                                         └──► Sentry (errors + 10% traces, send_default_pii=False)
```

Notice MailHog is removed in production (you supply real SMTP credentials via env vars), and `web` uses `expose: ["8001"]` instead of `ports:` so only Nginx—not the public internet—can talk directly to Gunicorn.

### Two real deployment gotchas to spot before going live!

1. **HTTP redirect loop if you run `docker-compose.prod.yml` directly without upstream TLS:**
   - `config/settings/production.py:15` sets `SECURE_SSL_REDIRECT = True` and trusts `HTTP_X_FORWARDED_PROTO == "https"`.
   - `nginx/nginx.conf` listens only on port `80` (no `443` / SSL cert block!) and sets `proxy_set_header X-Forwarded-Proto $scheme;` (which is `http`!).
   - Without an external TLS-terminating load balancer (ALB / Cloudflare) sitting in front setting `X-Forwarded-Proto: https`, every request to `http://<server>/...` gets redirected to `https://` forever!
2. **Static files volume isn't shared between `web` and `nginx`:**
   - `start-prod.sh` runs `collectstatic` (via `COLLECT_STATIC: "true"` in `entrypoint.sh`) inside the `web` container's `/app/staticfiles/`, and `nginx.conf` aliases `/static/` to `/app/staticfiles/` inside the **`nginx` container**—yet `docker-compose.prod.yml` doesn't mount a shared volume for `/app/staticfiles/` or `/app/media/`! Fortunately, `WhiteNoiseMiddleware` inside `web` can serve static files if Nginx forwards them, though Nginx's `location /static/` block will return 404 without a shared volume.

### Secret scanning (`.gitleaks.toml`)

`gitleaks` scans the Git history on every CI run to catch accidentally committed secrets. Remember our API key prefix is `sk_live_`—the same prefix Stripe uses for live secret keys! So `.gitleaks.toml` allowlists **one** literal fake string (`sk_live_totallyfake` from `tests/test_api_keys.py`) using singular `[allowlist]` (compatible across all gitleaks 8.x versions).

## Do

1. Open `docker-compose.prod.yml`, `scripts/start-prod.sh`, `nginx/nginx.conf`, `config/settings/production.py`, and `.gitleaks.toml`.
2. Notice the `nginx.conf` `client_max_body_size 10M;` and `proxy_read_timeout 60s;` (matching Gunicorn's `--timeout 60`!).

## Check

Confirm from the files you opened:
- `docker-compose.prod.yml` passes `REQUIREMENTS: production` to `Dockerfile` (installing `gunicorn`, `sentry-sdk`, `whitenoise`).
- `production.py` sets `send_default_pii=False` in `sentry_sdk.init(...)` so user emails/IPs aren't accidentally uploaded to Sentry.
- `production.py` only initializes Sentry `if SENTRY_DSN:` (safe when blank!).

## Line by line

### Piece 1 — `scripts/start-prod.sh`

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

- **Lines 5–7:** `4` worker processes × `2` threads (`gthread`) = **8 concurrent HTTP requests** served in parallel, configurable via env vars.
- **Lines 9–10:** `--access-logfile -` and `--error-logfile -` write to stdout/stderr so Docker / cloud log collectors capture everything cleanly.

### Piece 2 — `nginx/nginx.conf`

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

- **Lines 12–15:** Passes the real `Host`, client IP (`X-Forwarded-For`), and protocol (`X-Forwarded-Proto`) down to Django so `client_ip()` and `SECURE_PROXY_SSL_HEADER` work behind the proxy.
- **Lines 18–26:** Intended to serve static/media files directly with long browser caching (`30d`/`7d`), though remember the missing shared Docker volume noted above!

### Piece 3 — `config/settings/production.py`

<!-- source: config/settings/production.py:11-36 -->
```python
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

- **Lines 16–18:** **HSTS** tells browsers to use HTTPS *exclusively* for 1 year (including subdomains), blocking SSL-downgrade attacks.
- **Lines 19–20:** Ensures cookies are only ever sent over HTTPS (combined with `HTTPONLY = True` from `base.py:347-348`, blocking JavaScript theft via XSS).
- **Line 24:** Inserts `WhiteNoiseMiddleware` right after `SecurityMiddleware` (index `1`). Remember `base.py`'s `MIDDLEWARE` is mutated in place here (harmless per process, just worth knowing).
- **Lines 30–36:** Enables Sentry for **both** Django web requests and Celery worker crashes, sampling 10% of performance traces (`0.1`) and omitting PII by default.

## If it didn't work

| You see | It means | Fix |
|---|---|---|
| Browser loops infinitely redirecting to `https://` behind local prod Compose | `SECURE_SSL_REDIRECT = True` while Nginx listens on port `80` (`$scheme` is `http`). | Terminate TLS at an upstream ALB/proxy setting `X-Forwarded-Proto: https` (or add a 443 TLS block to Nginx). |
| `/static/admin/...` returns `404` from Nginx in prod Compose | `web` collects static files to its own container disk; `nginx` has no shared volume at `/app/staticfiles/`. | Mount a shared Docker volume into both `web` and `nginx`, or proxy `/static/` to Gunicorn so WhiteNoise serves it. |
| `gitleaks` fails after adding a new test key named `sk_live_...` | Default Stripe rule detects `sk_live_` tokens. | Use an already-allowlisted dummy pattern or hash/generate keys dynamically in tests instead of hardcoding fake `sk_live_` literals. |

## Quiz

1. Why does `docker-compose.prod.yml` use `expose: ["8001"]` on `web` instead of `ports: ["8001:8001"]`?
2. What two things go wrong if you launch `docker-compose.prod.yml` as-is with no upstream load balancer?
3. Why does `.gitleaks.toml` use singular `[allowlist]` rather than `[[allowlists]]`?

---

**Previous:** [7.1 · Celery tasks and email templates](01-celery-tasks-and-email-templates.md) · **Next:** [7.3 · Tests, factories, linting, and CI](03-tests-factories-and-ci.md)

<details><summary>Quiz answers</summary>

1. `expose` keeps port `8001` reachable only inside Docker's internal network so all external traffic must enter through `nginx` on port `80`.
2. (1) `SECURE_SSL_REDIRECT = True` causes a redirect loop because Nginx sends `X-Forwarded-Proto: http` on port `80`; (2) Nginx's `/static/` alias points to `/app/staticfiles/`, which isn't mounted from the `web` container via a shared volume.
3. As documented in `.gitleaks.toml`, singular `[allowlist]` is understood by every gitleaks 8.x release, whereas older 8.x releases silently ignore plural `[[allowlists]]` and report the allowlisted literal as a leak.

</details>
