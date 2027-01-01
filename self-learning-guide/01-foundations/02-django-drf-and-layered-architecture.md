# 1.2 · Django, DRF, and Layered Architecture

**Time:** 30 min · **Before this:** [1.1 · HTTP APIs, Status Codes, and JSON](01-http-apis-and-json.md) · **Part:** [Part 1](README.md)

**You will learn:**
- What **Django**, **Django REST Framework (DRF)**, **ORM models**, and **migrations** do
- How **Django middleware** wraps every request like layers of an onion
- How this repository organizes code into **bounded contexts** (`apps/*`) and four clean layers (`views → services → selectors → models`)

## Read

If you have only written standalone Python scripts, Django can feel magical at first. Strip away the magic and it is just a structured pipeline of Python functions:

- **Django** is the web framework: it reads settings, routes URLs to Python code, talks to PostgreSQL via its **ORM** (Object-Relational Mapper), runs middleware, and manages schema **migrations** (versioned scripts generated from your model classes).
- **DRF (Django REST Framework)** sits inside Django and adds JSON API tools: **serializers** (validate incoming JSON and format outgoing objects), auth classes, permissions, throttling, pagination, and custom exception handling.
- **Bounded contexts** (this repo's term for its `apps/` folders): each app owns one business domain (`users`, `subscriptions`, `api_keys`, etc.) rather than dumping every model in the whole project into one giant file.

### The ORM and migrations in plain English

Instead of writing raw SQL strings like `SELECT * FROM subscriptions_plan WHERE slug = 'free'`, you define a Python class (a **model**) inheriting from `models.Model`. Django's **ORM** translates calls like `Plan.objects.filter(slug="free").first()` into safe parameterized SQL for PostgreSQL. When you change a model field, a **migration** file (such as `apps/users/migrations/0001_initial.py`) records the exact table/column/index change so every database stays in sync.

### The middleware "onion"

Think of **middleware** like nested envelopes (or layers of an onion) around your view:

```text
Request  --> [Layer 1 before] --> [Layer 2 before] --> [View]
Response <-- [Layer 1 after]  <-- [Layer 2 after]  <-- [View]
```

Notice the critical order rule! **Layer 1** runs *first* on the way in and *last* on the way out. Layer 2 runs *second* on the way in and *first* on the way out. In Lesson 3.3 and 6.1, you will see a real bug in this repo caused directly by flipping two layers in `MIDDLEWARE`!

**Where the analogy stops being true:** Unlike a physical onion, a middleware layer can stop early (for example, reject a request) and return a response without ever calling the inner layers or the view.

### The four-layer rule used in this repository

| Layer | File name convention | Allowed responsibility | Example |
| --- | --- | --- | --- |
| **1. View** | `views.py` | HTTP only: parse request, call serializer/service/selector, return `Response` | `apps/subscriptions/views.py` |
| **2. Service** | `services.py` | Business rules, state transitions, `@transaction.atomic` writes, queueing tasks | `apps/subscriptions/services.py` |
| **3. Selector** | `selectors.py` | Read-only ORM queries | `apps/users/selectors.py` |
| **4. Model** | `models.py` | Table schema, DB constraints, indexes, tiny row helpers | `apps/subscriptions/models.py` |

Why bother splitting a view into four files? Because `services.py` has **no HTTP objects** (`request`, `Response`). That means a Celery task, a management command, a pytest test, or an admin action can call `expire_due_subscriptions()` directly without faking an HTTP request!

## Do

1. Compare the files inside `apps/users/` and `apps/subscriptions/` by running this read-only command from the **repository root**:

```powershell
Get-ChildItem apps\users, apps\subscriptions -Name
```

2. Inspect `apps/users/apps.py` and `apps/users/selectors.py` (shown below in **Line by line**).
3. Trace the middleware onion on paper: if `MIDDLEWARE = [A, B, C]`, write the exact order in which `A`, `B`, `C`, and `View` run *before* the view and *after* the view.

## Check

- You should see the same layer filenames repeated across apps (`models.py`, `selectors.py`, `services.py`, `serializers.py`, `views.py`, `urls.py`).
- Note two small exceptions you will meet later: `apps/common/` has no `views.py`/`urls.py` (it holds shared building blocks), and `apps/dashboard/` has no `models.py`/`services.py` (it only composes reads from other apps).
- Your middleware order on paper must be: `A before → B before → C before → View → C after → B after → A after`.

## Line by line

### Piece 1: `apps/users/apps.py` (how Django registers an app)

<!-- source: apps/users/apps.py:1-9 -->
```python
from django.apps import AppConfig


class UsersConfig(AppConfig):
    name = "apps.users"
    verbose_name = "Users"

    def ready(self) -> None:  # pragma: no cover
        from . import signals  # noqa: F401
```

- **Lines 4–6** · Subclassing `AppConfig` tells Django this folder is the `apps.users` application. Every app in `apps/` has an `apps.py` file like this.
- **Lines 8–9** · `ready()` runs once when Django finishes booting. Importing `signals` here guarantees any future signal handlers get registered at startup. (`# noqa: F401` silences Ruff's "unused import" warning; `# pragma: no cover` excludes it from coverage stats.)

### Piece 2: `apps/users/selectors.py` (a tiny read-only selector)

<!-- source: apps/users/selectors.py:1-12 -->
```python
"""Read-side queries for users."""
from __future__ import annotations

from .models import User


def get_user_by_email(email: str) -> User | None:
    return User.objects.filter(email__iexact=email.strip()).first()


def get_active_user_by_id(user_id) -> User | None:
    return User.objects.filter(id=user_id, is_active=True).first()
```

- **Line 7–8** · `email__iexact` is Django ORM lookup syntax meaning "case-insensitive exact match" (`Alice@Example.com` matches `alice@example.com`). `.strip()` trims accidental spaces. `.first()` returns the matching `User` object or `None` instead of crashing.
- **Lines 11–12** · Fetches only active users (`is_active=True`), hiding disabled accounts cleanly at the query layer.

## If it didn't work

| You see | It means | Fix |
| --- | --- | --- |
| Trying to picture `A before -> B before -> A after -> B after` | Easy mistake with middleware! Middleware uses nested function calls (`self.get_response(request)`). | Remember: `B` returns *to* `A`, so `B`'s post-view code always finishes *before* `A`'s post-view code runs. |
| Wondering why `apps/analytics/` has no `views.py` or `urls.py` | Analytics exposes its data through `apps/dashboard/views.py`, keeping analytics focused on logging and aggregation. | Check `config/urls.py` (Lesson 2.2) to see which apps expose HTTP routes. |

## Quiz

1. Why do `services.py` functions avoid taking Django's `request` object as an argument?
2. In `apps/users/selectors.py:8`, what does `.first()` return if no user matches the email?
3. If `RequestLoggingMiddleware` sits *outside* `RequestAnalyticsMiddleware` in `MIDDLEWARE`, whose post-view code runs **first** after the view returns?

---

**Previous:** [1.1 · HTTP APIs, Status Codes, and JSON](01-http-apis-and-json.md) · **Next:** [1.3 · Hashing, Tokens, and Background Jobs](03-hashing-tokens-and-background-jobs.md)

<details><summary>Quiz answers</summary>

1. Keeping HTTP concerns out of `services.py` lets the same business logic run from views, Celery background tasks, management commands, Django admin, and unit tests without building fake HTTP requests.
2. `None`. That is why the return type annotation is `User | None` and callers can write `if get_user_by_email(email):` safely.
3. `RequestAnalyticsMiddleware`'s post-view code runs **first**, because it is the *inner* layer. That is exactly why reading `request._duration_ms` (set by the outer `RequestLoggingMiddleware`) returns `0`—we will inspect both files in Lessons 3.3 and 6.1.

</details>
