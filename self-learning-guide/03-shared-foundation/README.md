# Part 3 · Shared Foundation (`apps/common/`)

**Time:** about 1 hr 30 min · **Before this:** [Part 2 · Config and Runtime](../02-config-and-runtime/README.md)

Every business app imports building blocks from `apps/common/`. Learning these 10 small files now means every app in Parts 4–6 will click into place immediately.

| # | Lesson | Focus |
| --- | --- | --- |
| 3.1 | [Base Models, Utils, and Validators](01-base-models-utils-and-validators.md) | `UUIDModel`, `TimeStampedModel`, `BaseModel`, token/hash/IP helpers, password validator |
| 3.2 | [Exceptions, Error Envelopes, and Pagination](02-exceptions-responses-and-pagination.md) | `DomainError` hierarchy, `custom_exception_handler`, `success()`, `DefaultPagination` |
| 3.3 | [Permissions, Throttling, and Middleware](03-permissions-throttling-and-middleware.md) | RBAC classes, `PlanScopedUserThrottle`, `RequestIDMiddleware`, `RequestLoggingMiddleware` |

---

Back to [Guide Home](../README.md) · Previous: [Part 2](../02-config-and-runtime/README.md) · Next part: [Part 4 · Users and Auth](../04-users-and-auth/README.md)
