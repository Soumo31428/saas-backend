# Part 1 · Foundations From Basic Python

**Time:** about 60 minutes · **Before this:** [Part 0 · Start Here](../00-start-here/README.md)

If you know basic Python (`def`, `class`, `dict`, `list`, `if`), this part bridges every missing concept before we open the configuration and app code. We only cover ideas this repository actually uses—nothing extra.

## Lessons

| # | Lesson | Focus |
|---|---|---|
| 1.1 | [HTTP APIs and JSON](01-http-apis-and-json.md) | Requests, responses, methods, headers, status codes, JSON envelopes, and URL versioning |
| 1.2 | [Django, DRF, and layered architecture](02-django-drf-and-layers.md) | ORM models, migrations, serializers, views, middleware nesting, and `View -> Service -> Selector -> Model` |
| 1.3 | [Security, tokens, and background jobs](03-security-tokens-and-async-jobs.md) | Argon2 vs SHA-256, constant-time compare, JWTs, API keys, UUIDs, atomic transactions, Redis, and Celery |

---

**Previous part:** [Part 0 · Start Here](../00-start-here/README.md) · **Next part:** [Part 2 · Config and Runtime](../02-config-and-runtime/README.md)
