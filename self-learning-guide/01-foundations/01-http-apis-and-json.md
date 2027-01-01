# 1.1 · HTTP APIs, Status Codes, and JSON

**Time:** 20 min · **Before this:** [Part 1 Index](README.md) · **Part:** [Part 1](README.md)

**You will learn:**
- What an **HTTP API** and an **endpoint** are
- How **HTTP methods**, **headers**, **status codes**, and **JSON** carry data in this repository
- The difference between **authentication** and **authorization**
- How this repo wraps success and error responses in consistent **envelopes**

## Read

Imagine a restaurant with no menu photos—just a printed order slip. A waiter walks your slip (the **request**) to the kitchen (the **server**). The kitchen sends back a plate plus a short status note (the **response**).

An **API (Application Programming Interface)** works the same way for software: instead of HTML web pages meant for human eyes, this server exchanges structured plain text called **JSON** (JavaScript Object Notation), which looks almost identical to Python `dict`s and `list`s (with `true`/`false`/`null` instead of `True`/`False`/`None`).

**Where the analogy stops being true:** A waiter remembers your face, whereas HTTP is *stateless*—each request must carry its own proof of identity (a header) every single time.

### Parts of an HTTP request in this repo

1. **HTTP method** (verb):
   - `GET` — read data (`GET /api/v1/users/me/`)
   - `POST` — create something or trigger an action (`POST /api/v1/auth/login/`)
   - `PATCH` — update part of an existing record (`PATCH /api/v1/users/me/`)
2. **URL path**: `method + path` together form an **endpoint** (for example, `POST /api/v1/api-keys/`).
3. **HTTP headers** (`Name: Value` metadata lines):
   - `Authorization: Bearer <access-token>` — proves identity with a JWT
   - `X-API-Key: sk_live_<your-key>` — proves identity with an API key
   - `X-Request-ID: <id>` — returned on responses so logs can be matched to a request
4. **Body** (optional JSON sent on `POST` or `PATCH`).

### Authentication vs authorization

- **Authentication**: *"Who are you?"* (checked via JWT or API key; failing usually gives `401`).
- **Authorization (permissions)**: *"Are you allowed to do this?"* (for example, is your role `staff` or `admin`?; failing usually gives `403`).

### Status codes used in `saas-backend-api`

| Code | Meaning | Real example in this repo |
| --- | --- | --- |
| `200` | OK | `GET /health/`, `GET /api/v1/users/me/` |
| `201` | Created | `POST /api/v1/auth/register/`, `POST /api/v1/api-keys/` |
| `400` | Bad input / validation failed | Weak password or invalid verification token |
| `401` | Unauthorized (not authenticated) | Missing/invalid API key or unverified email on login |
| `403` | Forbidden (authenticated, not allowed) | Customer calling `/api/v1/dashboard/system/overview/` or exceeding key limit |
| `404` | Not found | Unknown plan slug or session ID |
| `409` | Conflict with current state | Registering with an already-taken email |
| `429` | Too many requests | Rate limit or monthly request quota exceeded |
| `500` | Unexpected server error | Unhandled Python exception caught by `custom_exception_handler` |

### JSON envelopes and OpenAPI docs

Frontends hate guessing whether an endpoint returns `{"detail": "..."}` or `["bad"]`. This repo wraps most success responses in `{"success": true, "message": "...", "data": ...}` (an **envelope**) and wraps DRF errors in `{"error": {"code": "...", "message": "...", "details": {...}}}`.

It also auto-generates **OpenAPI 3** documentation—a machine-readable catalog of every endpoint—served visually through **Swagger UI** (`/api/docs/`) and **Redoc** (`/api/redoc/`).

## Do

1. Read this **illustrative example** of a login request and **predicted** success response (adapted from `apps/authentication/views.py` and `apps/common/responses.py`; not run live):

```http
POST /api/v1/auth/login/
Content-Type: application/json

{"email": "alice@example.com", "password": "<your-password>"}
```

```json
{
  "success": true,
  "message": "Login successful.",
  "data": {
    "refresh": "<jwt-refresh-token>",
    "access": "<jwt-access-token>",
    "user": {"id": "<uuid>", "email": "alice@example.com", "role": "customer", "...": "..."}
  }
}
```

2. Now inspect the real helper that builds success envelopes (`apps/common/responses.py`, shown below in **Line by line**) and the real `/health/` view in `config/urls.py`.
3. On paper, write the HTTP method, status code you expect, and header needed for: (a) checking if the server is alive, (b) updating your first name, (c) a customer trying to call a staff-only dashboard endpoint.

## Check

Check your paper answers against these predictions from the source code:

- (a) `GET /health/` → `200`, no auth header needed (`config/urls.py:19-21`).
- (b) `PATCH /api/v1/users/me/` → `200`, `Authorization: Bearer <access>` or `X-API-Key: sk_live_<key>` (`apps/users/views.py:32-42`).
- (c) `GET /api/v1/dashboard/system/overview/` as a `customer` → `403`, auth header required (`apps/dashboard/views.py:124-136`).

## Line by line

<!-- source: apps/common/responses.py:1-21 -->
```python
"""Response envelope helpers for consistent success payloads."""
from __future__ import annotations

from typing import Any

from rest_framework import status as http_status
from rest_framework.response import Response


def success(data: Any = None, message: str = "", status: int = http_status.HTTP_200_OK) -> Response:
    """Wrap a successful response in a consistent envelope.

    Example:
        return success({"id": ...}, "Created", status=201)
    """
    payload: dict[str, Any] = {"success": True}
    if message:
        payload["message"] = message
    if data is not None:
        payload["data"] = data
    return Response(payload, status=status)
```

- **Lines 6–7** · Imports DRF's HTTP status constants (`HTTP_200_OK = 200`) and `Response`, which converts a Python `dict` into JSON automatically.
- **Line 10** · Gives sensible defaults: no body data, no message, status `200`.
- **Line 16** · Starts every wrapped payload with `"success": True` (becomes JSON `true`).
- **Lines 17–20** · Adds `"message"` only when non-empty and `"data"` only when `data is not None`—notice it uses `is not None` instead of `if data:` so an empty list `[]` or `0` is still included!
- **Line 21** · Returns the DRF `Response` object. Note: two endpoints in the repo intentionally or incidentally skip `success()` (`UserListView` returns a paginated object, and `RefreshView` inherits SimpleJWT's raw token response).

## If it didn't work

| You see | It means | Fix |
| --- | --- | --- |
| Mixing up `401` and `403` | `401` = we do not know who you are (unauthenticated); `403` = we know who you are, and you lack permission. | Ask: "Did the server accept the user's identity?" No → `401`. Yes, but denied → `403`. |
| Confusing `PATCH` with `POST` | `POST` creates or runs an action; `PATCH` updates selected fields on an existing resource. | Check `apps/users/views.py`: `MeView` uses `get` to read and `patch` to update profile fields. |
| Expecting `"data"` key when `success(message="Logged out.")` is called | Line 19 omits `"data"` when `data is None`. | Check `apps/common/responses.py:19-20`—only `{"success": true, "message": "Logged out."}` is returned. |

## Quiz

1. In `apps/common/responses.py` line 19, what would break if the author had written `if data:` instead of `if data is not None:`?
2. Which HTTP status code does this API return for an unverified user with the right password vs a verified `customer` calling a staff-only endpoint?
3. Why is HTTP called "stateless", and how do protected endpoints in this repository solve that?

---

**Previous:** [Part 1 Index](README.md) · **Next:** [1.2 · Django, DRF, and Layered Architecture](02-django-drf-and-layered-architecture.md)

<details><summary>Quiz answers</summary>

1. Valid empty values like `[]` (no API keys yet) or `{}` or `0` are *falsy* in Python, so `if data:` would silently drop the `"data"` key from the JSON response. `is not None` preserves empty lists and dictionaries.
2. Unverified user on login gets `401` (`code: "email_not_verified"`—authentication failed). A verified customer calling a staff endpoint gets `403` (authorization failed).
3. Each HTTP request arrives independently without built-in memory of earlier requests. Clients therefore send an identity proof header on every protected request: either `Authorization: Bearer <JWT>` or `X-API-Key: sk_live_<key>`.

</details>
