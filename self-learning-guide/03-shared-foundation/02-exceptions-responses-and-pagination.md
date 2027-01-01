# 3.2 · Exceptions, Error Envelopes, and Pagination

**Time:** 30 min · **Before this:** [3.1 · Base Models, Utils, and Validators](01-base-models-utils-and-validators.md) · **Part:** [Part 3](README.md)

**You will learn:**
- Why service functions raise `DomainError` subclasses instead of returning HTTP `Response` objects
- How `custom_exception_handler` turns DRF errors, Django `Http404`/`PermissionDenied`, and crashes into one JSON envelope
- Why unmatched URLs return Django's HTML 404 instead of the JSON envelope
- How `DefaultPagination` shapes list responses and caps `page_size`

## Read

Think of `exceptions.py` and `exception_handler.py` like a restaurant's kitchen buzzer and front-desk translator:

- Inside `services.py` (the kitchen), code raises plain semantic errors: `Conflict("An account with this email already exists.", code="email_taken")` or `QuotaExceeded(...)`. It never builds JSON or HTTP responses.
- When that exception bubbles up through DRF, `custom_exception_handler` (the translator wired in `config/settings/base.py:216`) catches it and sends back the uniform JSON envelope:

```json
{
  "error": {
    "code": "email_taken",
    "message": "An account with this email already exists.",
    "details": {}
  }
}
```

**Where the analogy stops being true:** Notice `DomainError` inherits from DRF's `APIException` (`exceptions.py:15`), so it *does* carry an HTTP `status_code` attribute (a pragmatic shortcut so DRF's default handler automatically sets `400`/`401`/`403`/`404`/`409`/`429`/`503` without needing a separate lookup table).

### Unhandled vs DRF-handled errors

If a URL does not match **any** route in `config/urls.py` (like `/api/v1/nonexistent-path/`), Django itself returns an HTML 404 page *before* DRF ever runs—so `custom_exception_handler` is **not** called! (You will see `tests/test_common.py` stumble right into this distinction in Lesson 7.3.)

### Pagination

**Pagination** chops large lists into manageable pages so a single `GET /api/v1/users/` cannot dump 100,000 rows into memory. `DefaultPagination` defaults to `25` rows per page and allows `?page_size=50`, capped at `max_page_size = 100`.

## Do

1. Read `apps/common/exceptions.py`, `apps/common/exception_handler.py`, and `apps/common/pagination.py` below.
2. Trace by hand what `custom_exception_handler` returns for each input:
   - Case A: `raise Conflict("Already subscribed.", code="already_subscribed")`
   - Case B: DRF serializer field error `{"email": [ErrorDetail("Enter a valid email.", code="invalid")]}`
   - Case C: unexpected `ZeroDivisionError("division by zero")`

## Check

Compare your hand trace to the code:

- **Case A**: status `409`, `error.code = "already_subscribed"`, `error.message = "Already subscribed."`, `error.details = {}`.
- **Case B**: status `400`, `error.code = "invalid"`, `error.message = "email: Enter a valid email."`, `error.details = {"fields": {"email": [...]}}`.
- **Case C**: `drf_default_handler` returns `None`, so lines 56–68 log the full traceback server-side (`logger.exception(...)`) and return HTTP `500` with generic message `"An unexpected error occurred."`—never leaking internal Python tracebacks to clients!

## Line by line

### Piece 1: `apps/common/exceptions.py`

<!-- source: apps/common/exceptions.py:1-71 -->
```python
"""Domain-level exception hierarchy.

Service-layer code raises these; the DRF exception handler translates them to
HTTP responses with a consistent JSON envelope. Keeps business logic free of
HTTP concerns.
"""
from __future__ import annotations

from typing import Any

from rest_framework import status
from rest_framework.exceptions import APIException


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

- **Lines 22–29** · Lets callers attach structured `details` (like `{"limit": 1000, "used": 1000}` on `QuotaExceeded`) and a machine-readable `code` (`"quota_exceeded"`).
- **Lines 32–71** · Seven semantic subclasses covering the exact failure modes of a SaaS API. Note: `ServiceUnavailable` is defined here for completeness even if no current view raises it yet.

### Piece 2: `apps/common/exception_handler.py`

<!-- source: apps/common/exception_handler.py:29-102 -->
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

- **Lines 47–52** · Converts Django's `Http404` and `DjangoPermissionDenied` into `APIException` so `drf_default_handler` respects them uniformly.
- **Lines 56–68** · Safety net for unexpected bugs: logs the real stack trace on the server, hides it from the client behind a generic `internal_error` 500 response.
- **Lines 72–84** · Subtle DRF detail! When you raise `Conflict("...", code="email_taken")`, `exc.default_code` is *still* `"conflict"`—the custom code `"email_taken"` lives on `exc.detail.code`. Extracting `detail.code` (or the first field error's `.code`) ensures callers receive `"email_taken"` instead of generic `"conflict"`.
- **Lines 92–93** · Merges `exc.extra_details` (such as `{"limit": 1, "current": 1}`) into `error.details`.

### Piece 3: `apps/common/pagination.py`

<!-- source: apps/common/pagination.py:1-26 -->
```python
"""Pagination defaults."""
from __future__ import annotations

from rest_framework.pagination import PageNumberPagination
from rest_framework.response import Response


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

- **Lines 11–13** · Default 25 items; clients may ask for `?page_size=500`, and DRF clamps it to `100` so nobody can request a million rows in one shot.
- **Lines 16–26** · Returns pagination metadata directly (`count`, `total_pages`, `current_page`, `page_size`, `next`, `previous`, `results`)—note it is **not** wrapped in `success()`!

## If it didn't work

| You see | It means | Fix |
| --- | --- | --- |
| `error.code` comes back as `"conflict"` instead of your custom string | You forgot to pass `code="..."` when raising `Conflict(...)`, or raised a non-DRF exception. | Pass `code="your_code"` so DRF stores it on `exc.detail.code`. |
| Unmatched route returns HTML `<h1>Not Found</h1>` | Django's URL resolver failed before any DRF view ran. | Only DRF view exceptions pass through `custom_exception_handler`. |
| `?page_size=500` only returns 100 items | `max_page_size = 100` intentionally caps it. | Fetch subsequent pages using the `next` URL. |

## Quiz

1. Why does `custom_exception_handler` inspect `getattr(detail, "code", None)` instead of trusting `exc.default_code` alone?
2. What does a client receive when an unhandled `KeyError` crashes inside a DRF view? Why?
3. Look at `DefaultPagination.get_paginated_response`: does `GET /api/v1/users/` return a top-level `"success": true` key?

---

**Previous:** [3.1 · Base Models, Utils, and Validators](01-base-models-utils-and-validators.md) · **Next:** [3.3 · Permissions, Throttling, and Middleware](03-permissions-throttling-and-middleware.md)

<details><summary>Quiz answers</summary>

1. When you raise `Conflict("...", code="email_taken")`, the class attribute `default_code` stays `"conflict"`, while the per-instance custom code is attached to `exc.detail.code`. Checking `detail.code` surfaces the specific error code.
2. HTTP `500` with `{"error": {"code": "internal_error", "message": "An unexpected error occurred.", "details": {}}}`. The real exception traceback is logged server-side with `logger.exception` so internal code/secrets never leak to clients.
3. No. `DefaultPagination.get_paginated_response` returns `{"count", "total_pages", "current_page", "page_size", "next", "previous", "results"}` directly without calling `apps.common.responses.success()`.

</details>
