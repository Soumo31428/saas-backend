# Module 00 — Start Here

**Why this module matters:** Before reading business logic, you need a safe way to navigate the repository and a clear map of where execution starts.

**Prerequisites:** None. Basic familiarity with Python and HTTP APIs is helpful.

**Paths & symbols covered:**
- `README.md`, `Makefile`, `manage.py`
- `config/wsgi.py`, `config/asgi.py`, `config/celery.py`, `config/__init__.py`
- `apps/`, `config/`, `requirements/`, `scripts/`, `templates/`, `tests/`, `nginx/`

## Lessons

1. [00.1 How to use this guide](00.1-how-to-use-this-guide.md) — Learn the lesson rhythm, safety rules, and how to study this repo without modifying code.
2. [00.2 Project map and runtime entry points](00.2-project-map-and-entry-points.md) — Locate every bounded-context app and the 4 Python entry points into the system.

## Completion checkpoint

You can name the 7 apps under `apps/`, point to the CLI/WSGI/ASGI/Celery entry points, and explain why `.env` should never be inspected or pasted into notes.

**Next:** [Module 01 — Configuration and Runtime](../01-configuration-and-runtime/README.md)
