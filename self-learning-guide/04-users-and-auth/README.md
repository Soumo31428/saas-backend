# Part 4 · Users and Authentication

**Time:** about 2 hr 15 min · **Before this:** [Part 3 · Shared Foundation](../03-shared-foundation/README.md)

This part covers identity from end to end: the custom email-keyed `User` model, profile and password endpoints, hashed one-shot tokens, custom JWT claims, session tracking, and all 10 authentication endpoints—plus real-world subtleties hidden in session revocation and token rotation.

| # | Lesson | Focus |
| --- | --- | --- |
| 4.1 | [Custom User, Manager, Signals, and Admin](01-custom-user-manager-and-admin.md) | `UserRole`, `User`, `UserManager`, `admin.py`, `signals.py` |
| 4.2 | [User Selectors, Services, and Endpoints](02-user-selectors-services-and-endpoints.md) | `@transaction.atomic`, lazy import, `MeView`, `ChangePasswordView`, `UserListView` |
| 4.3 | [Auth Models and Custom JWT Claims](03-auth-models-and-jwt-claims.md) | `_ActiveTokenManager`, `EmailVerificationToken`, `PasswordResetToken`, `UserSession`, `tokens.py` |
| 4.4 | [Auth Services, Views, and Session Quirks](04-auth-services-views-and-session-quirks.md) | All 10 auth endpoints, silent anti-enumeration, transaction race, and session/rotation quirks |

---

Back to [Guide Home](../README.md) · Previous: [Part 3](../03-shared-foundation/README.md) · Next part: [Part 5 · Subscriptions and API Keys](../05-subscriptions-and-api-keys/README.md)
