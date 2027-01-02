# Part 4 · Users & Authentication (`apps/users/`, `apps/authentication/`)

**Time:** about 120 minutes · **Before this:** [Part 3 · Shared Foundation](../03-common-building-blocks/README.md)

Here you follow the entire user lifecycle: how email replaces username on a custom `User` model, how users update profiles and passwords, how hashed verification/reset tokens work, how JWTs carry custom claims, and how refresh rotation interacts with `UserSession`.

*(Background email sending and HTML/text email templates live in Part 7.1 alongside all other Celery tasks.)*

## Lessons

| # | Lesson | Focus |
|---|---|---|
| 4.1 | [Custom User, Manager, and Admin](01-custom-user-manager-and-admin.md) | `UserRole`, `User`, `UserManager`, `UserAdmin`, `apps.py`, and `signals.py` |
| 4.2 | [User selectors, services, and endpoints](02-user-selectors-services-and-endpoints.md) | `create_user` (auto-enrolls Free plan), `update_profile`, `change_password`, `/users/me/`, and staff `/users/` |
| 4.3 | [Auth models and JWT claims](03-auth-models-and-jwt-claims.md) | `_ActiveTokenManager`, `EmailVerificationToken`, `PasswordResetToken`, `UserSession`, and `CustomTokenObtainPairSerializer` |
| 4.4 | [Auth services, views, and session quirks](04-auth-services-views-and-session-quirks.md) | All 10 `/auth/` endpoints, atomic reset invalidation, logout blacklisting, and real rotation/claim quirks |

---

**Previous part:** [Part 3 · Shared Foundation](../03-common-building-blocks/README.md) · **Next part:** [Part 5 · Subscriptions and API Keys](../05-subscriptions-and-api-keys/README.md)
