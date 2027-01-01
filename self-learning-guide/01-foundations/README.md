# Part 1 · Web, Django, and Security Foundations

**Time:** about 1 hr 15 min · **Before this:** [Part 0 · Orientation and Setup](../00-start-here/README.md)

This part teaches only the backend concepts that `saas-backend-api` actually relies on—so you can read Django, DRF, authentication, and Celery code confidently with just basic Python.

| # | Lesson | Focus |
| --- | --- | --- |
| 1.1 | [HTTP APIs, Status Codes, and JSON](01-http-apis-and-json.md) | Requests, responses, headers, status codes, JSON envelopes, OpenAPI docs |
| 1.2 | [Django, DRF, and Layered Architecture](02-django-drf-and-layered-architecture.md) | ORM, migrations, middleware onion, `views → services → selectors → models` |
| 1.3 | [Hashing, Tokens, and Background Jobs](03-hashing-tokens-and-background-jobs.md) | Argon2 vs SHA-256, JWTs vs API keys, Redis, Celery worker & beat |

---

Back to [Guide Home](../README.md) · Previous: [Part 0](../00-start-here/README.md) · Next part: [Part 2 · Config and Runtime](../02-config-and-runtime/README.md)
