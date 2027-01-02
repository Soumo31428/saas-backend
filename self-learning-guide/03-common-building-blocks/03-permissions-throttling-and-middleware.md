# 3.3 · Permissions, Throttling, and Middleware

**Time:** 25 minutes · **Before this:** [3.2 · Exceptions, responses, and pagination](02-exceptions-responses-and-pagination.md) · **Part:** [Part 3](README.md)

**You will learn:**
- How all five RBAC permission classes in `apps/common/permissions.py` work (and how DRF composes them with `&` and `|`).
- How `PlanScopedUserThrottle` picks Redis rate-limit buckets—and why DRF lazy auth makes it fall back to `plan_free`!
- How `RequestIDMiddleware` + `contextvars` tag every log line during a request without passing `request` everywhere.
- How `RequestLoggingMiddleware` times every request and skips noisy paths.

## Read

> **How this repo uses permissions, throttling & middleware**
> - *Permissions:* `IsStaffOrAbove` checks this project's custom `user.role` (`"admin"` or `"staff"`), **not** Django's `is_staff` boolean. `IsOwner` exists as a reusable helper, though views today filter querysets by `user=request.user` instead.
> - *Throttling:* Instead of one fixed `user` rate, `PlanScopedUserThrottle` picks `plan_free` / `plan_pro` / `plan_enterprise` dynamically — though watch the lazy-auth catch below!
> - *Middleware:* `RequestIDMiddleware` saves the request ID in Python's `contextvars` so every log line includes `req=<id>` without passing `request` around.

Think of these three files as the **bouncer, speed bump, and flight recorder** of every request:
- **Permissions (`permissions.py`)** = bouncer checking your wristband (`role`, `is_verified`, ownership).
- **Throttling (`throttling.py`)** = speed bump counting how many requests you sent in the last minute in Redis.
- **Middleware (`middleware.py`)** = flight recorder stamping a unique `X-Request-ID` on the request, attaching it to every log line inside that request via Python's `contextvars`, and recording how many milliseconds the request took.

### Subtle quirk alert: `PlanScopedUserThrottle`

Look closely at how `PlanScopedUserThrottle` resolves the plan: it reads `getattr(request, "subscription_plan_slug", None)`, which `SubscriptionContextMiddleware` sets! Because `SubscriptionContextMiddleware` runs **before** DRF authenticates JWT/API-key headers (recall Lesson 1.2!), `request.subscription_plan_slug` is **still `"free"`** for stateless JWT and API-key requests! So even Pro and Enterprise users authenticated via Bearer token or `X-API-Key` will hit the `plan_free` (`60/min`) bucket unless `SubscriptionContextMiddleware` (or the throttle itself) looks up the subscription after DRF runs authentication. We revisit this in Part 5.2 and Part 7.4.

### Why `contextvars.ContextVar` instead of a global variable?

A plain global variable `CURRENT_REQUEST_ID = ""` breaks immediately when two users hit the server at the same time (Thread B overwrites Thread A's ID). Python's `contextvars.ContextVar` gives each thread or async task its own isolated value—like giving every chef their own clipboard! Always resetting it in `finally:` guarantees a reused worker thread never leaks an old request ID into the next request.

## Do

1. Open `apps/common/permissions.py`, `apps/common/throttling.py`, and `apps/common/middleware.py`.
2. Notice which classes in `permissions.py` are actively wired into views today (`IsStaffOrAbove` is used in `UserListView` and the three staff dashboard views; `IsAuthenticatedAndVerified`, `IsAdmin`, `IsOwner`, and `ReadOnly` are reusable building blocks ready for views).
3. Trace this quick `contextvars` demo in PowerShell (illustrative example — standard Python):

```powershell
python -c "import contextvars; cv = contextvars.ContextVar('req_id', default='-'); print('before:', cv.get()); tok = cv.set('abc123'); print('inside:', cv.get()); cv.reset(tok); print('after:', cv.get())"
```

## Check

Output should be:
```text
before: -
inside: abc123
after: -
```
Notice how `cv.reset(tok)` restores the default `"-"` cleanly.

## Line by line

### Piece 1 — `apps/common/permissions.py`

<!-- source: apps/common/permissions.py:15-63 -->
```python
class IsAuthenticatedAndVerified(BasePermission):
    """Authenticated user whose email is verified."""

    message = "Email verification required."

    def has_permission(self, request: Request, view: APIView) -> bool:
        user = request.user
        return bool(user and user.is_authenticated and getattr(user, "is_verified", False))


class IsAdmin(BasePermission):
    """User has the Admin role."""

    message = "Admin role required."

    def has_permission(self, request: Request, view: APIView) -> bool:
        user = request.user
        return bool(user and user.is_authenticated and getattr(user, "role", None) == "admin")


class IsStaffOrAbove(BasePermission):
    """User is Staff or Admin."""

    message = "Staff or Admin role required."

    def has_permission(self, request: Request, view: APIView) -> bool:
        user = request.user
        return bool(
            user
            and user.is_authenticated
            and getattr(user, "role", None) in {"admin", "staff"}
        )


class IsOwner(BasePermission):
    """Object-level: the requesting user owns the object (by `user` attribute)."""

    message = "You do not own this resource."

    def has_object_permission(self, request: Request, view: APIView, obj: Any) -> bool:
        owner = getattr(obj, "user", None) or getattr(obj, "owner", None)
        return owner is not None and owner == request.user


class ReadOnly(BasePermission):
    """Allows GET/HEAD/OPTIONS regardless."""

    def has_permission(self, request: Request, view: APIView) -> bool:
        return request.method in {"GET", "HEAD", "OPTIONS"}
```

- **Lines 22, 32, 42–45:** Every check verifies `user and user.is_authenticated` first and uses `getattr(..., None)` so Django's `AnonymousUser` (which lacks `.role` and `.is_verified`) never causes an `AttributeError`.
- **Lines 42–45:** Notice `IsStaffOrAbove` checks the custom `role` field (`"admin"` or `"staff"`), **not** Django's `is_staff` boolean! Keep that distinction in mind when creating test/admin users.
- **Lines 54–56:** `IsOwner` defines `has_object_permission` (only called by DRF generic views or explicit `self.check_object_permissions(request, obj)` — custom `APIView`s in this repo filter by `user=request.user` in queries instead!).

### Piece 2 — `apps/common/throttling.py`

<!-- source: apps/common/throttling.py:15-40 -->
```python
class PlanScopedUserThrottle(SimpleRateThrottle):
    """Rate-limit authenticated users by their subscription plan.

    Unauthenticated users fall through to other throttles (e.g. AnonRateThrottle).
    """

    cache_format = "throttle_%(scope)s_%(ident)s"
    scope = "plan_free"  # placeholder; overwritten per-request

    def get_cache_key(self, request: Request, view: Any) -> str | None:
        if not request.user or not request.user.is_authenticated:
            return None

        plan_slug = self._user_plan_slug(request)
        self.scope = f"plan_{plan_slug}"
        self.rate = self.get_rate()
        self.num_requests, self.duration = self.parse_rate(self.rate)

        return self.cache_format % {"scope": self.scope, "ident": request.user.pk}

    @staticmethod
    def _user_plan_slug(request: Request) -> str:
        """Resolve the user's plan slug. Falls back to 'free'."""
        # Set by SubscriptionContextMiddleware
        plan_slug = getattr(request, "subscription_plan_slug", None)
        return plan_slug or "free"
```

- **Lines 25–26:** Returning `None` skips this throttle for anonymous users so `AnonRateThrottle` handles them (`30/min`).
- **Lines 28–33:** Dynamically swaps `self.scope` to `plan_free` / `plan_pro` / `plan_enterprise`, fetches the rate from `REST_FRAMEWORK["DEFAULT_THROTTLE_RATES"]`, and builds a Redis key like `throttle_plan_free_<uuid>`. Notice a second subtle detail: if marketing adds a new plan slug `"team"` in PostgreSQL without adding `"plan_team"` to `DEFAULT_THROTTLE_RATES`, `self.get_rate()` would raise `ImproperlyConfigured`!
- **Lines 35–40:** Reads `request.subscription_plan_slug` (which stays `"free"` for JWT/API-key auth because middleware ran before DRF auth!).

### Piece 3 — `apps/common/middleware.py`

<!-- source: apps/common/middleware.py:20-75 -->
```python
# Carries the current request ID so RequestIDLogFilter can reach it without
# threading the request through every call site.
_request_id_ctx: contextvars.ContextVar[str] = contextvars.ContextVar(
    "request_id", default="-"
)


class RequestIDLogFilter(logging.Filter):
    """Inject the current request ID into log records as `request_id`."""

    def filter(self, record: logging.LogRecord) -> bool:
        record.request_id = _request_id_ctx.get()
        return True


class RequestIDMiddleware:
    HEADER = "HTTP_X_REQUEST_ID"
    RESPONSE_HEADER = "X-Request-ID"

    def __init__(self, get_response: Callable[[HttpRequest], HttpResponse]) -> None:
        self.get_response = get_response

    def __call__(self, request: HttpRequest) -> HttpResponse:
        request_id = request.META.get(self.HEADER) or uuid.uuid4().hex
        request.request_id = request_id  # type: ignore[attr-defined]
        token = _request_id_ctx.set(request_id)
        try:
            response = self.get_response(request)
        finally:
            _request_id_ctx.reset(token)
        response[self.RESPONSE_HEADER] = request_id
        return response


class RequestLoggingMiddleware:
    """Log each request with method, path, status, and duration."""

    def __init__(self, get_response: Callable[[HttpRequest], HttpResponse]) -> None:
        self.get_response = get_response

    def __call__(self, request: HttpRequest) -> HttpResponse:
        start = time.monotonic()
        response = self.get_response(request)
        duration_ms = int((time.monotonic() - start) * 1000)
        # Skip noisy health/static
        if not request.path.startswith(("/static/", "/health")):
            logger.info(
                "%s %s -> %s in %sms",
                request.method,
                request.path,
                response.status_code,
                duration_ms,
            )
        # Stash duration so analytics middleware can read it
        request._duration_ms = duration_ms  # type: ignore[attr-defined]
        return response
```

- **Lines 21–31:** Connects to `LOGGING["filters"]["request_id"]` in `config/settings/base.py`. Every log record gets `req=<id>` (or `req=-` outside HTTP requests, like in Celery tasks!).
- **Line 42:** Reuses an incoming `X-Request-ID` header if a frontend/gateway sent one (distributed tracing), otherwise generates a 32-char hex UUID4.
- **Lines 44–48:** `try ... finally: _request_id_ctx.reset(token)` ensures the ID is cleaned up **even if the view raises an exception**.
- **Line 61:** Uses `time.monotonic()` rather than `time.time()` because a monotonic clock never jumps backwards if the server syncs its clock via NTP.
- **Line 74:** **Bookmark this line!** It sets `request._duration_ms` *after* `self.get_response(request)` returns — which is **too late** for `RequestAnalyticsMiddleware` inside it! You'll trace that exact bug in Lesson 6.1.

## If it didn't work

| You see | It means | Fix |
|---|---|---|
| A Pro user using JWT gets throttled at 60/min instead of 600/min | `SubscriptionContextMiddleware` ran before DRF authenticated the JWT, leaving `subscription_plan_slug = "free"`. | Read Lesson 5.2 and Part 7.4 for why and how a fix works (resolving the plan inside the throttle or lazily on `request.user`). |
| A staff user with `is_staff=True` gets `403` on `GET /api/v1/users/` | `IsStaffOrAbove` checks `user.role in {"admin", "staff"}`, not `user.is_staff`. | Set `role="staff"` or `role="admin"` on the user record. |
| Log formatter crashes with `KeyError: 'request_id'` in a custom script | A handler used the `verbose` format without attaching `RequestIDLogFilter`. | Include `"filters": ["request_id"]` on any handler referencing `{request_id}`. |

## Quiz

1. Why does `RequestIDMiddleware` call `_request_id_ctx.reset(token)` inside a `finally:` block?
2. Why does `RequestLoggingMiddleware` use `time.monotonic()` instead of `time.time()`?
3. What happens in `PlanScopedUserThrottle` if a user is authenticated as a **Pro** customer via `Authorization: Bearer <jwt>`?

---

**Previous:** [3.2 · Exceptions, responses, and pagination](02-exceptions-responses-and-pagination.md) · **Next:** [Part 4 · Users and Authentication](../04-users-and-auth/README.md)

<details><summary>Quiz answers</summary>

1. If the view raises an exception, `finally:` still runs and restores the previous context value, preventing one request's ID from leaking into subsequent requests or logs on the same thread.
2. `time.time()` reflects wall-clock time and can jump backwards during NTP clock adjustments, producing negative durations. `time.monotonic()` only moves forward.
3. Because `SubscriptionContextMiddleware` runs before DRF decodes the JWT, `request.subscription_plan_slug` remains `"free"`, so `PlanScopedUserThrottle` uses the `plan_free` bucket (`60/min`) instead of `plan_pro` (`600/min`).

</details>
