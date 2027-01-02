# 3.2 · Exceptions, Responses, and Pagination

**Time:** 30 minutes · **Before this:** [3.1 · Base models, utils, and validators](01-base-models-utils-and-validators.md) · **Part:** [Part 3](README.md)

**You will learn:**
- How domain exceptions (`DomainError` subclasses) decouple services from HTTP responses.
- How `custom_exception_handler()` turns DRF, Django, domain, and unhandled errors into one JSON envelope.
- When `success()` and `DefaultPagination` are used (and the one inconsistency to watch for).

## Read

> **How this repo uses exceptions & responses**
> - *Usually in small DRF tutorials:* Views return `Response({"detail": "bad"}, status=400)` in different shapes across endpoints.
> - *In this repo:* Services raise `DomainError` subclasses (`Conflict`, `NotFound`, `QuotaExceeded`, etc.), and one central handler (`custom_exception_handler`) wraps every DRF error into `{"error": {"code", "message", "details"}}`. Most success responses use `success(...)` — except `GET /api/v1/users/` (uses `DefaultPagination`) and `POST /api/v1/auth/token/refresh/` (uses SimpleJWT's raw response).
> - *Why:* Frontends can parse every error from one predictable shape while services stay free of HTTP `Response` objects.

Think of a restaurant kitchen passing a sticky note to the waiter: instead of the chef shouting "HTTP 409!" at a customer, the service raises `Conflict("Already subscribed to this plan.", code="already_subscribed")`, and `custom_exception_handler` turns it into this JSON shape:

```json
{
  "error": {
    "code": "quota_exceeded",
    "message": "Monthly quota of 1000 requests exceeded for plan 'free'.",
    "details": {"plan": "free", "limit": 1000, "used": 1000}
  }
}
```

Where the analogy stops: `DomainError` actually inherits from DRF's `APIException` (which carries `status_code`), so services stay clean of `Request`/`Response` objects while still mapping neatly to HTTP status codes.

### Exception hierarchy (`apps/common/exceptions.py`)

| Class | HTTP status | Default `code` | Typical use |
|---|---|---|---|
| `DomainError` | 400 | `domain_error` | Base class; adds `self.extra_details` |
| `ValidationError` | 400 | `validation_error` | Invalid/expired verification or reset token |
| `AuthenticationFailed` | 401 | `authentication_failed` | Wrong current password, unverified email at login, bad refresh token |
| `PermissionDenied` | 403 | `permission_denied` | API key plan limit reached |
| `NotFound` | 404 | `not_found` | Missing session, plan, subscription, API key |
| `Conflict` | 409 | `conflict` | Duplicate email, already subscribed, already revoked |
| `QuotaExceeded` | 429 | `quota_exceeded` | Monthly request quota hit |
| `ServiceUnavailable` | 503 | `service_unavailable` | Available base error (unused so far in apps) |

## Do

1. Open `apps/common/exceptions.py`, `apps/common/exception_handler.py`, `apps/common/responses.py`, and `apps/common/pagination.py`.
2. Notice the **two** error shapes `_normalize_details()` handles in `exception_handler.py` and trace each one by hand:
   - Input A: `{"email": [ErrorDetail("Enter a valid email.", code="invalid")]}`
   - Input B: `["Token required."]`
   - Input C: `ErrorDetail("Email verification required.", code="email_not_verified")`

## Check

Predicted from `_normalize_details()` and `custom_exception_handler()` (we verify the envelope in `tests/test_common.py` in Part 7.3):
- Input A -> `code: "invalid"`, `message: "email: Enter a valid email."`, `details: {"fields": {...}}`
- Input B -> `code: "error"` (or class `default_code`), `message: "Token required."`, `details: {"errors": ["Token required."]}`
- Input C -> `code: "email_not_verified"`, `message: "Email verification required."`, `details: {}` (plus `extra_details` if it's a `DomainError`).

*(Remember: `tests/test_common.py` was not run locally here.)*

## Line by line

### Piece 1 — `apps/common/exceptions.py`

<!-- source: apps/common/exceptions.py:15-29 -->
```python
class DomainError(APIException):
    """Base class for all domain/business-rule errors."""

    status_code = status.HTTP_400_BAD_REQUEST
    default_detail = "A domain error occurred."
    default_code = "domain_error"

    def __init__(
        self,
        message: str | None = None,
        code: str | None = None,
        details: dict[str, Any] | None = None,
    ) -> None:
        super().__init__(detail=message or self.default_detail, code=code or self.default_code)
        self.extra_details = details or {}
```

- **Line 28:** Calls `APIException.__init__`, which wraps `detail` in DRF's `ErrorDetail` object carrying `.code`. That's why passing `code="email_taken"` overrides `default_code="conflict"` on a single error instance!
- **Line 29:** Stores optional structured metadata (like `{"limit": 1, "current": 1}`) on `self.extra_details`, which `custom_exception_handler` merges into `error.details`.

<!-- source: apps/common/exceptions.py:32-71 -->
```python
class ValidationError(DomainError):
    status_code = status.HTTP_400_BAD_REQUEST
    default_detail = "Invalid input."
    default_code = "validation_error"


class AuthenticationFailed(DomainError):
    status_code = status.HTTP_401_UNAUTHORIZED
    default_detail = "Authentication failed."
    default_code = "authentication_failed"


class PermissionDenied(DomainError):
    status_code = status.HTTP_403_FORBIDDEN
    default_detail = "Permission denied."
    default_code = "permission_denied"


class NotFound(DomainError):
    status_code = status.HTTP_404_NOT_FOUND
    default_detail = "Resource not found."
    default_code = "not_found"


class Conflict(DomainError):
    status_code = status.HTTP_409_CONFLICT
    default_detail = "Conflict with current resource state."
    default_code = "conflict"


class QuotaExceeded(DomainError):
    status_code = status.HTTP_429_TOO_MANY_REQUESTS
    default_detail = "Subscription quota exceeded."
    default_code = "quota_exceeded"


class ServiceUnavailable(DomainError):
    status_code = status.HTTP_503_SERVICE_UNAVAILABLE
    default_detail = "Service temporarily unavailable."
    default_code = "service_unavailable"
```

- **Lines 32–71:** Each subclass sets just three attributes (`status_code`, `default_detail`, `default_code`). Notice `ServiceUnavailable` is ready to use even though no view raises it yet.

### Piece 2 — `apps/common/exception_handler.py`

<!-- source: apps/common/exception_handler.py:29-41 -->
```python
def _normalize_details(detail: Any) -> tuple[str, dict[str, Any]]:
    """Reduce DRF's varied error detail shapes to (message, details)."""
    if isinstance(detail, dict):
        # Field errors. First field/first message becomes the headline.
        try:
            first_field, first_errs = next(iter(detail.items()))
            first_message = first_errs[0] if isinstance(first_errs, list) else str(first_errs)
            return f"{first_field}: {first_message}", {"fields": detail}
        except StopIteration:
            return "Invalid input.", {}
    if isinstance(detail, list):
        return str(detail[0]) if detail else "Invalid input.", {"errors": detail}
    return str(detail), {}
```

- **Lines 31–38:** DRF serializer errors arrive as a dict mapping field names to lists of messages. `_normalize_details` promotes the first error into a readable headline while keeping every field error inside `details.fields`.
- **Lines 37–38:** Handles an empty dict `{}` gracefully without crashing on `StopIteration`.

<!-- source: apps/common/exception_handler.py:44-102 -->
```python
def custom_exception_handler(exc: Exception, context: dict[str, Any]) -> Response | None:
    """DRF exception handler hook. Returns a uniform error envelope."""
    # Translate Django built-ins so DRF handles them too
    if isinstance(exc, Http404):
        exc = APIException(detail="Resource not found.", code="not_found")
        exc.status_code = status.HTTP_404_NOT_FOUND
    elif isinstance(exc, DjangoPermissionDenied):
        exc = APIException(detail="Permission denied.", code="permission_denied")
        exc.status_code = status.HTTP_403_FORBIDDEN

    response = drf_default_handler(exc, context)

    if response is None:
        # Unhandled exception — log and return generic 500
        logger.exception("Unhandled exception in API view", exc_info=exc)
        return Response(
            {
                "error": {
                    "code": "internal_error",
                    "message": "An unexpected error occurred.",
                    "details": {},
                }
            },
            status=status.HTTP_500_INTERNAL_SERVER_ERROR,
        )

    # Prefer the per-instance code on the ErrorDetail (set when the exception
    # was raised with code="..."), falling back to the class default.
    code = getattr(exc, "default_code", "error")
    detail = getattr(exc, "detail", None)
    detail_code = getattr(detail, "code", None)
    if isinstance(detail_code, str):
        code = detail_code
    elif isinstance(detail, dict):
        # field-level errors: pick the first field's first error code
        for field_errs in detail.values():
            first = field_errs[0] if isinstance(field_errs, list) and field_errs else field_errs
            inner = getattr(first, "code", None)
            if isinstance(inner, str):
                code = inner
                break

    if isinstance(exc, APIException) and isinstance(exc.detail, str | list | dict):
        message, details = _normalize_details(exc.detail)
    else:
        message = str(exc)
        details = {}

    if isinstance(exc, DomainError):
        details = {**details, **exc.extra_details}

    response.data = {
        "error": {
            "code": code,
            "message": message,
            "details": details,
        }
    }
    return response
```

- **Lines 47–52:** Converts Django's `Http404` and `DjangoPermissionDenied` into `APIException` so they still return the JSON envelope. (**Caveat:** an unmatched URL never enters a DRF view, so Django's own HTML 404 still bypasses this handler — see `tests/test_common.py`!)
- **Lines 56–68:** Normally DRF returns `None` for unexpected Python crashes (like `ZeroDivisionError`), which triggers Django's HTML 500 traceback page. Here, `custom_exception_handler` logs the full stack trace internally and sends a safe, generic `internal_error` JSON envelope so stack traces never leak to clients!
- **Lines 70–84:** Carefully extracts the most specific error code (instance `ErrorDetail.code` -> first field error code -> class `default_code` -> `"error"`).
- **Lines 92–93:** Merges `extra_details` on `DomainError` subclasses using dict unpacking (`{**a, **b}`).

### Piece 3 — `apps/common/pagination.py`

<!-- source: apps/common/pagination.py:8-26 -->
```python
class DefaultPagination(PageNumberPagination):
    """Page-number pagination with a `page_size` query param (capped)."""

    page_size = 25
    page_size_query_param = "page_size"
    max_page_size = 100

    def get_paginated_response(self, data):  # type: ignore[override]
        return Response(
            {
                "count": self.page.paginator.count,
                "total_pages": self.page.paginator.num_pages,
                "current_page": self.page.number,
                "page_size": self.get_page_size(self.request),
                "next": self.get_next_link(),
                "previous": self.get_previous_link(),
                "results": data,
            }
        )
```

- **Lines 11–13:** Defaults to 25 items per page; callers can pass `?page_size=50`, capped at `max_page_size = 100` so nobody can request `?page_size=1000000` and crash the DB!
- **Lines 16–26:** Adds `total_pages`, `current_page`, and `page_size` on top of DRF's standard `count`/`next`/`previous`/`results`. Notice it returns this dict directly (without the `{"success": true, "data": ...}` wrapper from `responses.py` — a small consistency detail for frontend clients calling `GET /api/v1/users/`).

*(We already walked through `apps/common/responses.py` in Lesson 1.1.)*

## If it didn't work

| You see | It means | Fix |
|---|---|---|
| A `500` response hides the Python traceback | `custom_exception_handler` caught an unhandled error intentionally so internals don't leak. | Check the server logs (`logger.exception("Unhandled exception in API view")`) with the matching `X-Request-ID`. |
| Unmatched route returns HTML `404` instead of JSON | Django's URL router 404s before DRF runs. | Add a custom `handler404` in `config/urls.py` if you ever want JSON 404s for unknown paths too. |
| `?page_size=500` still returns only 100 items | `max_page_size = 100` caps it silently. | Paginate through `?page=2`, `?page=3`, etc. |

## Quiz

1. Why does `custom_exception_handler` return a generic `"An unexpected error occurred."` when `drf_default_handler` returns `None` instead of including `str(exc)`?
2. Why does `DomainError.__init__` store `self.extra_details` separately instead of putting it into `detail`?
3. What JSON keys does `GET /api/v1/users/` return at the top level compared to `GET /api/v1/users/me/`?

---

**Previous:** [3.1 · Base models, utils, and validators](01-base-models-utils-and-validators.md) · **Next:** [3.3 · Permissions, throttling, and middleware](03-permissions-throttling-and-middleware.md)

<details><summary>Quiz answers</summary>

1. Returning raw exception text or stack traces to clients can expose internal file paths, SQL queries, or library versions (security leak). Logging the traceback server-side keeps debugging easy without exposing internals.
2. DRF's `APIException.detail` gets turned into `ErrorDetail` string/list/dict messages by `super().__init__`. Keeping `extra_details` as a separate dict lets the handler merge structured fields (`plan`, `limit`, `used`) straight into `error.details`.
3. `GET /api/v1/users/` uses `DefaultPagination.get_paginated_response()`, so top-level keys are `count`, `total_pages`, `current_page`, `page_size`, `next`, `previous`, `results`. `GET /api/v1/users/me/` uses `success()`, so top-level keys are `success` and `data`.

</details>
