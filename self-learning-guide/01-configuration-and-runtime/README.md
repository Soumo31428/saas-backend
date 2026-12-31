# Module 01 — Configuration and Runtime

**Why this module matters:** Every Django app in this repo depends on split settings, middleware ordering, URL mounting, and container startup scripts. Understanding this layer prevents surprises when reading feature apps.

**Prerequisites:** [Module 00 — Start Here](../00-start-here/README.md).

**Paths & symbols covered:**
- `config/settings/base.py`, `development.py`, `production.py`, `test.py`
- `requirements/base.txt`, `development.txt`, `production.txt`
- `config/urls.py` (`health`, `api_v1_patterns`, `urlpatterns`)
- `Dockerfile`, `docker-compose.yml`, `docker-compose.prod.yml`, `scripts/entrypoint.sh`, `scripts/start-prod.sh`

## Lessons

1. [01.1 Split settings and environment boundaries](01.1-settings-split-and-env.md) — How `base.py`, `development.py`, `production.py`, and `test.py` layer settings and dependencies.
2. [01.2 URL routing, Docker Compose, and container startup](01.2-urls-docker-and-startup.md) — How `/api/v1/` routes mount and how containers boot safely.

## Completion checkpoint

You can trace where any setting comes from, explain why `test.py` sets `os.environ.setdefault(...)` *before* importing `base.py`, and trace the exact sequence inside `scripts/entrypoint.sh`.

**Next:** [Module 02 — Shared Foundation](../02-shared-foundation/README.md)
