# Part 7 · Background Jobs, Production, Testing & Capstone

**Time:** about 115 minutes · **Before this:** [Part 6 · Analytics and Dashboard](../06-analytics-and-dashboard/README.md)

In this final part you connect the asynchronous Celery jobs and email templates, inspect how production deploys behind Nginx and Gunicorn (plus gitleaks secret scanning), walk through the full `pytest` suite and 5-job GitHub Actions CI pipeline, and finish with a complete capstone review and safe hands-on exercises.

## Lessons

| # | Lesson | Focus |
|---|---|---|
| 7.1 | [Celery tasks and email templates](01-celery-tasks-and-email-templates.md) | Email retry tasks, HTML + plaintext templates, expiry sweep task, daily rollup task, and Beat scheduling |
| 7.2 | [Production topology and security](02-production-topology-and-security.md) | `docker-compose.prod.yml`, `start-prod.sh`, `nginx.conf` (and TLS loop note!), `production.py`, Sentry, WhiteNoise, and `.gitleaks.toml` |
| 7.3 | [Tests, factories, linting, and CI](03-tests-factories-and-ci.md) | `pyproject.toml`, `pytest.ini`, `conftest.py`, `factories.py`, all 5 test files, `.github/workflows/ci.yml`, and coverage gaps |
| 7.4 | [Capstone: end-to-end and next steps](04-capstone-end-to-end-and-next-steps.md) | Full-system review, independent tracing exercises, production checklist, and grounded next steps |

---

**Previous part:** [Part 6 · Analytics and Dashboard](../06-analytics-and-dashboard/README.md) · **Appendices:** [Repository Map](../appendices/repository-map.md) · [End-to-End Walkthrough](../appendices/end-to-end-walkthrough.md)
