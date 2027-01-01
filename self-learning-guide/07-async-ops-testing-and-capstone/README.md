# Part 7 · Async Jobs, Production, Testing, and Capstone

**Time:** about 2 hr 20 min · **Before this:** [Part 6 · Analytics and Dashboard](../06-analytics-and-dashboard/README.md)

This final part connects background tasks, HTML/plaintext email templates, the production Nginx/Gunicorn deployment stack, the pytest suite and GitHub Actions CI pipeline, and a capstone walkthrough summarizing the entire system.

| # | Lesson | Focus |
| --- | --- | --- |
| 7.1 | [Celery Tasks and Email Templates](01-celery-tasks-and-email-templates.md) | `send_verification_email`, `send_password_reset_email`, templates, nightly expiry & rollup tasks |
| 7.2 | [Production Topology and Security](02-production-topology-and-security.md) | `docker-compose.prod.yml`, Gunicorn, `nginx.conf`, `production.py`, static/TLS caveats |
| 7.3 | [Tests, Factories, and CI Pipeline](03-tests-factories-and-ci.md) | `conftest.py`, `factories.py`, 5 test modules, `ci.yml`, `.gitleaks.toml`, coverage table |
| 7.4 | [Capstone: Full System and Next Steps](04-capstone-end-to-end-and-next-steps.md) | Synthesis, scratch challenge, completion criteria, production checklist, next explorations |

---

Back to [Guide Home](../README.md) · Previous: [Part 6](../06-analytics-and-dashboard/README.md) · Final part
