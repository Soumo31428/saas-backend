# Part 2 · Entry Points, Settings, Routing, and Docker

**Time:** about 1 hr 10 min · **Before this:** [Part 1 · Foundations](../01-foundations/README.md)

This part reads the project's outer shell: how Django and Celery boot, why settings are split across four files, how root URLs dispatch traffic and generate OpenAPI docs, and how Docker Compose wires all six dev services together.

| # | Lesson | Focus |
| --- | --- | --- |
| 2.1 | [Entry Points and Split Settings](01-entrypoints-and-settings-split.md) | `config/__init__.py`, `wsgi.py`, `asgi.py`, and `config/settings/{base,development,production,test}.py` |
| 2.2 | [Root URLs and OpenAPI Docs](02-root-urls-and-openapi.md) | `config/urls.py`, `/health/`, `/api/v1/`, Swagger UI, Redoc, `debug_toolbar` |
| 2.3 | [Docker, Requirements, and Startup Scripts](03-docker-scripts-and-local-run.md) | `requirements/*.txt`, `Dockerfile`, `docker-compose.yml`, `scripts/entrypoint.sh`, `Makefile` |

---

Back to [Guide Home](../README.md) · Previous: [Part 1](../01-foundations/README.md) · Next part: [Part 3 · Shared Foundation](../03-shared-foundation/README.md)
