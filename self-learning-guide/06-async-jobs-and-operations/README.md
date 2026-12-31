# Module 06 — Async Jobs and Operations

**Why this module matters:** Slow work (SMTP email) and periodic maintenance (subscription expiry, daily rollups) run outside the HTTP request cycle via Celery, while production adds Nginx, Gunicorn, WhiteNoise, Sentry, and CI secret scanning.

**Prerequisites:** [Module 05 — Analytics and Dashboard](../05-analytics-and-dashboard/README.md).

**Paths & symbols covered:**
- `apps/authentication/tasks.py`, `apps/subscriptions/tasks.py`, `apps/analytics/tasks.py`
- `templates/emails/`: `base.html`, `verification.html`, `verification.txt`, `password_reset.html`, `password_reset.txt`
- `docker-compose.prod.yml`, `nginx/nginx.conf`, `scripts/start-prod.sh`, `config/settings/production.py`, `.gitleaks.toml`

## Lessons

1. [06.1 Celery tasks, beat scheduler, and email templates](06.1-celery-tasks-and-email-templates.md) — Every `@shared_task`, retry policy, and multipart HTML/text email rendering.
2. [06.2 Production topology, Nginx, Gunicorn, Sentry, and secret scanning](06.2-production-topology-and-security.md) — How production terminates TLS headers, serves static files, captures errors, and protects secrets.

## Completion checkpoint

You can list all 4 domain Celery tasks (plus `debug.ping`), explain how multipart email templates inherit `base.html`, and describe how Nginx, Gunicorn, WhiteNoise, and Sentry fit together in production.

**Next:** [Module 07 — Testing and End-to-End Traces](../07-testing-and-end-to-end-traces/README.md)
