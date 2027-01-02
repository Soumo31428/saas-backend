# 1.1 · HTTP APIs and JSON

**Time:** 20 minutes · **Before this:** [Part 0 Index](../00-start-here/README.md) · **Part:** [Part 1](README.md)

**You will learn:**
- What an HTTP request and response actually contain.
- What `GET`, `POST`, `PATCH`, headers, and status codes mean in this API.
- Why this project versions URLs under `/api/v1/` and wraps payloads in JSON envelopes.

## Read

Think of an **HTTP API** like ordering food through a drive-thru speaker instead of walking into the kitchen:
- You (the **client**: a web browser, mobile app, `curl`, or pytest `APIClient`) send a structured **request**.
- The server (this Django backend) prepares the result and sends back a structured **response**.
- Both sides speak **JSON** (text that looks almost identical to Python `dict` and `list` literals).

Where the analogy stops: an HTTP server is **stateless** by default. It does not automatically remember who spoke at the window two seconds ago, so every protected request must present proof of identity (a JWT token or API key) in a **header**.

### Anatomy of a request

```text
POST /api/v1/api-keys/ HTTP/1.1          <-- Method + Path
Host: localhost:8001                     <-- Header
Authorization: Bearer <access_token>     <-- Header (proof of identity)
Content-Type: application/json           <-- Header (body format)

{"name": "ci-bot"}                       <-- JSON Body
```

### HTTP methods used in this repo

| Method | Meaning | Example in this repo |
|---|---|---|
| `GET` | Read data without changing anything | `GET /api/v1/subscriptions/plans/` |
| `POST` | Create something or trigger an action | `POST /api/v1/auth/login/`, `POST /api/v1/api-keys/{id}/rotate/` |
| `PATCH` | Update part of an existing record | `PATCH /api/v1/users/me/` |

### Status codes this API returns

| Code | Meaning | When you see it here |
|---|---|---|
| `200` | OK | Successful reads, updates, logins, rotations, cancels |
| `201` | Created | Successful signup (`POST /auth/register/`) and new API key (`POST /api-keys/`) |
| `400` | Bad Request | Invalid JSON, weak password, invalid/expired verification or reset token |
| `401` | Unauthorized | Missing/wrong password, unverified email at login, bad/revoked API key, missing JWT |
| `403` | Forbidden | Valid user, but not allowed (customer hitting `/dashboard/system/...`, or exceeding API key limit) |
| `404` | Not Found | Missing session, plan, active subscription, or API key |
| `409` | Conflict | Duplicate email on signup, subscribing to current plan, revoking already-revoked key/session |
| `429` | Too Many Requests | Rate limit throttle hit, or `QuotaExceeded` error in service layer |
| `500` | Internal Server Error | Unhandled crash; error handler hides details and returns `internal_error` |

### Why `/api/v1/`?

**URL path versioning** puts `v1` right in the path (`/api/v1/users/me/`). If a future version changes response fields and would break old mobile apps, a team can add `/api/v2/` while keeping `/api/v1/` running.

### Envelopes (consistent JSON wrappers)

Instead of returning random shapes, this API uses two predictable JSON wrappers:
- **Success** (from `apps/common/responses.py`): `{"success": true, "message": "...", "data": {...}}` (note: paginated `GET /api/v1/users/` uses a pagination shape instead!).
- **Error** (from `apps/common/exception_handler.py`): `{"error": {"code": "...", "message": "...", "details": {...}}}`.

## Do

No live server is needed. Look at a **real request and response** from this project — creating an API key (matching `tests/test_api_keys.py:13-17` and `apps/api_keys/views.py:42-54`):

<!-- source: tests/test_api_keys.py:13-17 -->
```python
    def test_create_returns_plaintext_only_once(self, auth_client, user):
        resp = auth_client.post("/api/v1/api-keys/", {"name": "ci-bot"}, format="json")
        assert resp.status_code == 201
        body = resp.json()["data"]
        assert body["key"].startswith("sk_live_")
```

Then trace this mental exercise using a real endpoint from `apps/users/urls.py`:
- A logged-in user wants to change their `first_name` to `"Ada"`.
- Which **method**, **path**, **header**, and **JSON body** should they send?

## Check

Look at how that real test maps directly to HTTP + JSON:
- `auth_client.post(...)` sends `POST /api/v1/api-keys/` with JSON body `{"name": "ci-bot"}`.
- `resp.status_code == 201` means **Created**.
- `resp.json()["data"]` turns the JSON response back into a Python dictionary and reads the `"data"` key set by `apps/common/responses.py:success()`.

*(Note: `tests/test_api_keys.py` was not run locally here because `pytest` and PostgreSQL are not installed.)*

For the mental exercise:
- **Method:** `PATCH`
- **Path:** `/api/v1/users/me/`
- **Header:** `Authorization: Bearer <access_token>` and `Content-Type: application/json`
- **Body:** `{"first_name": "Ada"}`

## Line by line

Let's preview the one tiny function that powers most success responses in this repo (`apps/common/responses.py`). You will revisit it in Part 3.

<!-- source: apps/common/responses.py:10-21 -->
```python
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

- **Line 10:** Default parameters make the helper flexible: `message` is optional (`""`), `status` defaults to `200`, and `data` defaults to `None`.
- **Lines 16–20:** Builds a plain Python dictionary `payload`. Notice line 19 checks `if data is not None:` rather than `if data:`! Why? If an endpoint legitimately returns an empty list `[]` or `0`, `if data:` would drop the `"data"` key by mistake, whereas `is not None` preserves it!
- **Line 21:** Wraps `payload` in DRF's `Response`, which converts Python dicts/lists to JSON text and sets the HTTP status code.

## If it didn't work

| You see | It means | Fix |
|---|---|---|
| `json.decoder.JSONDecodeError` in the PowerShell command | Quotes were stripped or escaped differently by your shell. | In PowerShell, wrap the string in single quotes or run `python` interactively and paste the code. |
| Confusing `401` and `403` | Both mean "rejected", so beginners mix them up. | **`401` = Who are you?** (missing or invalid credentials). **`403` = I know who you are, and you're not allowed.** |
| Expecting `"data"` to vanish when `data=[]` | Confusing Python falsiness (`bool([]) == False`) with `None`. | Remember line 19 checks `data is not None`, so empty lists still appear as `"data": []`. |

## Quiz

1. Why does `PATCH /api/v1/users/me/` require an `Authorization` (or `X-API-Key`) header even if the user logged in 10 seconds ago?
2. Which HTTP status code does this API return when a Free user already has 1 active API key and tries to create a 2nd one—`401` or `403`? Why?
3. Why does `success()` use `if data is not None:` instead of `if data:`?

---

**Previous:** [Part 1 Index](README.md) · **Next:** [1.2 · Django, DRF, and layered architecture](02-django-drf-and-layers.md)

<details><summary>Quiz answers</summary>

1. HTTP is stateless: the server does not remember prior requests automatically, so each protected request must include its credential header.
2. `403 Forbidden`. The server knows who the user is (authentication succeeded), but their plan forbids creating another active key (authorization/policy denied).
3. An empty list `[]` or empty dict `{}` is falsy in Python, yet it is valid response data (for example, zero API keys or zero chart rows). Checking `is not None` ensures `"data": []` is still sent.

</details>
