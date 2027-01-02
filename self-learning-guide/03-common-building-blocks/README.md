# Part 3 · Shared Foundation (`apps/common/`)

**Time:** about 80 minutes · **Before this:** [Part 2 · Config and Runtime](../02-config-and-runtime/README.md)

Every business app in this repository stands on `apps/common/`. Learning these shared base classes, helpers, error envelopes, permissions, throttling, and middleware first makes Parts 4–6 dramatically easier to read.

## Lessons

| # | Lesson | Focus |
|---|---|---|
| 3.1 | [Base models, utils, and validators](01-base-models-utils-and-validators.md) | `UUIDModel`, `TimeStampedModel`, `BaseModel`, token/IP helpers, and `validate_strong_password` |
| 3.2 | [Exceptions, responses, and pagination](02-exceptions-responses-and-pagination.md) | `DomainError` hierarchy, `custom_exception_handler`, `success()`, and `DefaultPagination` |
| 3.3 | [Permissions, throttling, and middleware](03-permissions-throttling-and-middleware.md) | RBAC permission classes, `PlanScopedUserThrottle`, `RequestIDMiddleware`, `RequestIDLogFilter`, and `RequestLoggingMiddleware` |

---

**Previous part:** [Part 2 · Config and Runtime](../02-config-and-runtime/README.md) · **Next part:** [Part 4 · Users and Authentication](../04-users-and-auth/README.md)
