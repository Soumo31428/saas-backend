# Module 02 — Shared Foundation (`apps/common`)

**Why this module matters:** Every bounded-context app builds on `apps.common`. Once you know these small utility files, every later app reads twice as fast.

**Prerequisites:** [Module 01 — Configuration and Runtime](../01-configuration-and-runtime/README.md).

**Paths & symbols covered:**
- `apps/common/models.py`, `utils.py`, `validators.py`
- `apps/common/exceptions.py`, `exception_handler.py`, `responses.py`
- `apps/common/middleware.py`, `pagination.py`, `permissions.py`
- `config/settings/base.py` (`MIDDLEWARE`, `REST_FRAMEWORK`, `LOGGING`)

## Lessons

1. [02.1 Abstract base models, validators, and crypto helpers](02.1-base-models-and-crypto-helpers.md) — Shared UUID/timestamp bases, password rules, token hashing, and client IP extraction.
2. [02.2 Domain exceptions and JSON response envelopes](02.2-exceptions-and-response-envelopes.md) — How service errors become uniform JSON and how success payloads are shaped.
3. [02.3 Request middleware, pagination, permissions, and DRF defaults](02.3-middleware-and-drf-defaults.md) — Request-ID tracing, access logging, pagination, RBAC permissions, and DRF pipeline defaults.

## Completion checkpoint

You can explain why services raise `DomainError` subclasses instead of returning `Response`, trace how `X-Request-ID` reaches log lines, and list every DRF default configured in `base.py`.

**Next:** [Module 03 — Identity and Authentication](../03-identity-and-authentication/README.md)
