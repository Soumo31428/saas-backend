# Module 03 — Identity and Authentication (`apps/users`, `apps/authentication`)

**Why this module matters:** Multi-tenant SaaS security starts with identity. This module covers the custom email-keyed `User`, hashed one-shot verification/reset tokens, JWT claim enrichment, refresh rotation, and session revocation.

**Prerequisites:** [Module 02 — Shared Foundation](../02-shared-foundation/README.md).

**Paths & symbols covered:**
- `apps/users/`: `models.py`, `managers.py`, `selectors.py`, `services.py`, `serializers.py`, `views.py`, `urls.py`, `admin.py`, `apps.py`, `signals.py`
- `apps/authentication/`: `models.py`, `tokens.py`, `services.py`, `serializers.py`, `views.py`, `urls.py`

## Lessons

1. [03.1 Custom User model, manager, RBAC, and profile endpoints](03.1-custom-user-and-rbac.md) — Why `User` uses email + UUID PK, auto-enrollment on signup, and the 3 user endpoints.
2. [03.2 Registration, email verification, and password reset tokens](03.2-registration-and-hashed-tokens.md) — SHA-256 hashed one-shot tokens, atomic verification, and silent anti-enumeration endpoints.
3. [03.3 JWT claims, login sessions, refresh rotation, and logout](03.3-jwt-login-refresh-and-sessions.md) — Custom claims, why `LoginView` keeps auth classes, refresh rotation, and session revocation.

## Completion checkpoint

You can trace a user from `POST /api/v1/auth/register/` through email verification, JWT login, token refresh, logout, and password reset, and explain why `revoke_session()` differs from `logout()`.

**Next:** [Module 04 — Subscriptions and API Keys](../04-subscriptions-and-api-keys/README.md)
