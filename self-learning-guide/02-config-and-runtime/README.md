# Part 2 · Entrypoints, Settings, Routing & Containers

**Time:** about 70 minutes · **Before this:** [Part 1 · Foundations](../01-foundations/README.md)

Before diving into business features, you need to see how Python starts Django, how settings switch cleanly between development, production, and tests, how URLs connect all apps and OpenAPI docs, and how Docker runs the full six-service stack locally.

## Lessons

| # | Lesson | Focus |
|---|---|---|
| 2.1 | [Entrypoints and settings split](01-entrypoints-and-settings-split.md) | `manage.py`, `wsgi.py`, `asgi.py`, `celery.py`, `config/__init__.py`, `.env.example`, and `config/settings/*.py` |
| 2.2 | [Root URLs and OpenAPI docs](02-root-urls-and-openapi.md) | `config/urls.py`, `/health/`, `/api/v1/`, Swagger/Redoc, `debug_toolbar`, and screenshots |
| 2.3 | [Docker, scripts, Makefile, and local run](03-docker-scripts-and-local-run.md) | Multi-stage `Dockerfile`, `docker-compose.yml`, `scripts/entrypoint.sh`, `Makefile`, and `requirements/*.txt` |

---

**Previous part:** [Part 1 · Foundations](../01-foundations/README.md) · **Next part:** [Part 3 · Shared Foundation (`apps/common/`)](../03-common-building-blocks/README.md)
