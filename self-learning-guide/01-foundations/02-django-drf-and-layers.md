# 1.2 · Django, DRF, and Layered Architecture

**Time:** 20 minutes · **Before this:** [1.1 · HTTP APIs and JSON](01-http-apis-and-json.md) · **Part:** [Part 1](README.md)

**You will learn:**
- What Django, the ORM, migrations, Django REST Framework (DRF), and middleware do.
- Why this repo separates code into `views`, `serializers`, `services`, `selectors`, and `models`.
- How middleware wraps every request in nested order (and why *return order* is reversed!).

## Read

Think of **Django** as a steel frame for building a web server, and **Django REST Framework (DRF)** as the JSON-API interior built on top of it:
- **Model (`models.py`)** — a Python class representing a database table. Each instance is a row; each attribute (`email`, `status`) is a column.
- **ORM (Object-Relational Mapper)** — lets you write `User.objects.filter(is_active=True)` instead of raw SQL `SELECT * FROM users_user WHERE is_active = true`.
- **Migration (`migrations/*.py`)** — a versioned Python recipe telling PostgreSQL how to create or alter tables to match your `models.py`.
- **URL router (`urls.py`)** — maps a URL path like `/api/v1/api-keys/` to the Python view class that handles it.
- **Serializer (`serializers.py`)** — checks incoming JSON and picks which fields are safe to send back (never `password`!). *In this repo, serializers never call `.save()` — writes happen in `services.py`.*
- **View (`views.py`)** — handles HTTP details only: permissions, calling the serializer, calling a service or selector, and returning a `Response`. *In this repo, views use plain `APIView` subclasses instead of DRF ViewSets.*
- **Service (`services.py`)** — holds business rules and database *writes* (creating users, rotating keys, upgrading plans). Because services don't touch HTTP `request` objects, CLI commands and Celery tasks can call them too.
- **Selector (`selectors.py`)** — holds reusable database *reads* and summary queries (`get_active_subscription`, `daily_chart`). *In this repo, a few short single-line reads still sit right in `views.py`.*

Where the analogy stops: a steel frame is rigid, whereas Django lets you mix layers inside a view if you want—so keeping `views -> services -> selectors -> models` is a **team convention**, not something Python forces automatically. In fact, a few tiny views in this repo (like `UserListView` and `APIKeyListCreateView.get`) query simple reads straight from `Model.objects` without a separate selector file.

### Request journey through layered architecture

```text
HTTP Request
   │
   ▼
Middleware stack (runs top -> bottom on the way IN)
   │  RequestIDMiddleware
   │  RequestLoggingMiddleware
   │  RequestAnalyticsMiddleware
   │  SubscriptionContextMiddleware
   ▼
URL Router (config/urls.py -> apps/*/urls.py)
   ▼
DRF View (views.py)  ──► DRF Auth + Permissions + Throttling
   ├──► Serializer (validate input JSON)
   ├──► Service (write business logic + @transaction.atomic)
   └──► Selector (read/aggregate ORM queries)
   ▼
HTTP Response
   │
   ▼
Middleware stack (runs bottom -> top on the way OUT!)
```

Notice that **nested Russian doll** behavior of middleware! Because each middleware calls `response = self.get_response(request)`:
1. Code *before* `self.get_response(request)` runs **top-to-bottom** (outermost first).
2. Code *after* `self.get_response(request)` runs **bottom-to-top** (innermost first).

Remember this! In Parts 5 and 6 you will catch **two real bugs/quirks** caused by this exact timing:
- `SubscriptionContextMiddleware` runs *before* DRF authenticates JWT/API-key headers.
- `RequestAnalyticsMiddleware` reads `request._duration_ms` on the way out *before* `RequestLoggingMiddleware` sets it!

## Do

No files to edit and nothing to install. Trace a real request (`GET /api/v1/dashboard/overview/`) through the four custom middleware classes listed in `config/settings/base.py:94-97` on paper:

1. Write down the order they run on the way **in** (before `OverviewView.get()` runs).
2. Write down the order they run on the way **out** (after `OverviewView.get()` returns).
3. Now answer: if `RequestLoggingMiddleware` sets `request._duration_ms` on the way **out**, can `RequestAnalyticsMiddleware` read it on the way **out**?

## Check

Your trace should match this exact order (from `config/settings/base.py:94-97`):

```text
IN:  RequestIDMiddleware -> RequestLoggingMiddleware -> RequestAnalyticsMiddleware -> SubscriptionContextMiddleware
     -> OverviewView.get()
OUT: SubscriptionContextMiddleware -> RequestAnalyticsMiddleware -> RequestLoggingMiddleware -> RequestIDMiddleware
```

So the answer to step 3 is **no**! On the way out, `RequestAnalyticsMiddleware` runs *before* `RequestLoggingMiddleware` sets `request._duration_ms`. You will see that exact bug in the real code in Lesson 6.1.

## Line by line

Let's peek at `config/settings/base.py` lines 84–99 to see the exact middleware order this repo configures (we will revisit the full settings file in Part 2).

<!-- source: config/settings/base.py:84-98 -->
```python
MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "corsheaders.middleware.CorsMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
    # Custom middleware
    "apps.common.middleware.RequestIDMiddleware",
    "apps.common.middleware.RequestLoggingMiddleware",
    "apps.analytics.middleware.RequestAnalyticsMiddleware",
    "apps.subscriptions.middleware.SubscriptionContextMiddleware",
]
```

- **Lines 85–92:** Django's built-in middleware stack plus `corsheaders` (adds CORS headers for browser frontends). `AuthenticationMiddleware` (line 90) reads **Django session cookies**—it does *not* know about DRF JWT or API-key headers!
- **Line 94:** `RequestIDMiddleware` is the outermost custom middleware so every log line produced by inner middleware, views, and exception handlers already carries the request ID.
- **Line 95:** `RequestLoggingMiddleware` wraps analytics and views to measure total request duration.
- **Line 96:** `RequestAnalyticsMiddleware` wraps `SubscriptionContextMiddleware` and the view, recording `/api/v1/` requests after the response returns.
- **Line 97:** `SubscriptionContextMiddleware` is innermost, right before the view.

## If it didn't work

| You see | It means | Fix |
|---|---|---|
| `SyntaxError` in `python -c` | Older Python (<3.8) doesn't support `:=` (walrus operator), or quotes were altered. | Check `python --version` (this repo targets Python 3.12). |
| Confusing *service* and *selector* | Both sit between views and models. | **Selectors read** (return querysets, dicts, lists). **Services write / decide business rules** (create/update/delete, enforce limits, trigger Celery tasks). |
| Thinking `views.py` can never touch `models.py` | Clean architecture is a guideline here, not a compiler rule. | Small simple reads in views (like `Plan.objects.filter(is_active=True)`) do exist in this repo. Complex rules live in `services.py`. |

## Quiz

1. If you need to send a user signup flow from a new CLI management command (not HTTP), which layer from this repo should you call—the view or the service? Why?
2. Given `MIDDLEWARE` lines 94–97, in what exact order does code **after** `self.get_response(request)` execute across the four custom middleware classes?
3. Why does Django's `AuthenticationMiddleware` leave `request.user` as `AnonymousUser` when a client sends `Authorization: Bearer <jwt>`?

---

**Previous:** [1.1 · HTTP APIs and JSON](01-http-apis-and-json.md) · **Next:** [1.3 · Security, tokens, and background jobs](03-security-tokens-and-async-jobs.md)

<details><summary>Quiz answers</summary>

1. Call the service (`apps.authentication.services.register_user`). Services contain pure business logic and DB transactions without depending on HTTP `Request`/`Response` objects.
2. Innermost to outermost: `SubscriptionContextMiddleware` -> `RequestAnalyticsMiddleware` -> `RequestLoggingMiddleware` -> `RequestIDMiddleware`.
3. `AuthenticationMiddleware` only inspects Django session cookies. DRF's `JWTAuthentication` and `APIKeyAuthentication` run later, lazily inside the DRF view's dispatch step.

</details>
