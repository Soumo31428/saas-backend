# 4.2 · User Selectors, Services, and Endpoints

**Time:** 30 min · **Before this:** [4.1 · Custom User, Manager, Signals, and Admin](01-custom-user-manager-and-admin.md) · **Part:** [Part 4](README.md)

**You will learn:**
- How **`@transaction.atomic`** keeps user creation and Free-plan enrollment all-or-nothing
- Why `apps/users/services.py` uses a **lazy import** to avoid circular imports
- One tiny quirk in `update_profile` when a field value is `None`
- The three endpoints under `/api/v1/users/` (`me/`, `me/change-password/`, and staff list `""`)

## Read

Think of a **database transaction** (`@transaction.atomic`) like moving money between two bank accounts: either *both* steps finish (create user + enroll in Free plan), or *neither* happens. If `enroll_in_free_plan(user)` raises `NotFound("Free plan is not configured.")` because nobody ran `seed_plans`, PostgreSQL rolls back the brand-new `User` row automatically—leaving zero half-built orphan accounts!

You will also spot a **lazy import**: putting `from apps.subscriptions.services import enroll_in_free_plan` *inside* `create_user()` instead of at the top of the file. Why? Because `subscriptions` depends on `users` (`AUTH_USER_MODEL`), and putting cross-app service imports inside functions breaks circular import loops at startup.

### Endpoints in `apps/users/urls.py`

| Method & full path | View | Permission | Envelope |
| --- | --- | --- | --- |
| `GET /api/v1/users/me/` | `MeView.get` | `IsAuthenticated` | `success(UserSerializer)` |
| `PATCH /api/v1/users/me/` | `MeView.patch` | `IsAuthenticated` | `success(UserSerializer, "Profile updated.")` |
| `POST /api/v1/users/me/change-password/` | `ChangePasswordView.post` | `IsAuthenticated` | `success(message="Password changed.")` |
| `GET /api/v1/users/` | `UserListView.get` | `IsStaffOrAbove` | `DefaultPagination` (no `success` wrapper!) |

Notice how `MeView.patch` uses `ProfileUpdateSerializer` allowing *only* `first_name` and `last_name`—a user can never send `{"role": "admin", "is_verified": true}` to escalate their own privileges!

## Do

1. Read `apps/users/services.py`, `apps/users/serializers.py`, and `apps/users/views.py` below (we already read `apps/users/selectors.py` in Lesson 1.2).
2. Also open `apps/users/urls.py` and trace how `path("", UserListView.as_view())` becomes `/api/v1/users/`.
3. Mentally trace what happens if someone calls `services.update_profile(user, first_name=None, last_name="Lee")` directly from Python (bypassing `ProfileUpdateSerializer`).

## Check

- In `update_profile`, line 50 skips assigning `first_name` when `value is None`, yet line 52 computes `list(allowed & fields.keys()) + ["updated_at"]`, so `"first_name"` is still passed to `update_fields` (harmless—saves the old value—though mildly untidy). Through the HTTP endpoint, `ProfileUpdateSerializer` rejects `null` anyway.
- Notice `UserSerializer` marks `read_only_fields = fields` and deliberately omits `password`.

## Line by line

### Piece 1: `apps/users/services.py`

<!-- source: apps/users/services.py:1-63 -->
```python
"""User-domain business logic.

Orchestrates user creation and profile updates. Subscription assignment is
delegated to `apps.subscriptions.services` to keep concerns isolated.
"""
from __future__ import annotations

from typing import Any

from django.db import transaction

from apps.common.exceptions import Conflict

from .models import User, UserRole
from .selectors import get_user_by_email


@transaction.atomic
def create_user(
    *,
    email: str,
    password: str,
    first_name: str = "",
    last_name: str = "",
    role: str = UserRole.CUSTOMER,
) -> User:
    """Create a new user. Caller is responsible for sending verification email."""
    if get_user_by_email(email):
        raise Conflict("An account with this email already exists.", code="email_taken")

    user = User.objects.create_user(
        email=email,
        password=password,
        first_name=first_name.strip(),
        last_name=last_name.strip(),
        role=role,
    )

    # Auto-enroll new users in the Free plan. Imported lazily to avoid circular imports.
    from apps.subscriptions.services import enroll_in_free_plan

    enroll_in_free_plan(user)
    return user


def update_profile(user: User, **fields: Any) -> User:
    """Patch allowed profile fields on a user."""
    allowed = {"first_name", "last_name"}
    for key, value in fields.items():
        if key in allowed and value is not None:
            setattr(user, key, value)
    user.save(update_fields=list(allowed & fields.keys()) + ["updated_at"])
    return user


def change_password(user: User, current_password: str, new_password: str) -> None:
    """Validate the current password and update to a new one."""
    if not user.check_password(current_password):
        from apps.common.exceptions import AuthenticationFailed

        raise AuthenticationFailed("Current password is incorrect.", code="invalid_password")
    user.set_password(new_password)
    user.save(update_fields=["password", "updated_at"])
```

- **Line 20** · The bare `*` forces keyword-only arguments (`create_user(email=..., password=...)`), preventing callers from swapping `email` and `password` by position!
- **Lines 28–29** · Friendly pre-check returning HTTP `409` with `code="email_taken"` (PostgreSQL's `unique=True` still backs it up against simultaneous duplicate signups).
- **Lines 40–42** · Lazy import + call to `enroll_in_free_plan(user)` inside the same atomic transaction.
- **Line 48** · Allow-list (`allowed = {"first_name", "last_name"}`) prevents mass-assignment vulnerabilities (where a caller passes `role="admin"`).
- **Lines 58–63** · Requires verifying `current_password` before replacing it—and note: changing password does **not** revoke existing JWT refresh tokens/sessions (a calm security trade-off to remember!).

### Piece 2: `apps/users/views.py`

<!-- source: apps/users/views.py:23-77 -->
```python
class MeView(APIView):
    """Return / update the authenticated user."""

    permission_classes = [IsAuthenticated]

    @extend_schema(responses=UserSerializer, tags=["Users"], summary="Get current user")
    def get(self, request: Request) -> Response:
        return success(UserSerializer(request.user).data)

    @extend_schema(
        request=ProfileUpdateSerializer,
        responses=UserSerializer,
        tags=["Users"],
        summary="Update current user's profile",
    )
    def patch(self, request: Request) -> Response:
        serializer = ProfileUpdateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        user = services.update_profile(request.user, **serializer.validated_data)
        return success(UserSerializer(user).data, "Profile updated.")


class ChangePasswordView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(
        request=ChangePasswordSerializer,
        responses={200: OpenApiResponse(description="Password changed.")},
        tags=["Users"],
        summary="Change password",
    )
    def post(self, request: Request) -> Response:
        serializer = ChangePasswordSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        services.change_password(
            request.user,
            serializer.validated_data["current_password"],
            serializer.validated_data["new_password"],
        )
        return success(message="Password changed.")


class UserListView(APIView):
    """Admin/staff: list users."""

    permission_classes = [IsStaffOrAbove]
    pagination_class = DefaultPagination

    @extend_schema(responses=UserSerializer(many=True), tags=["Users"], summary="List users (admin)")
    def get(self, request: Request) -> Response:
        qs = User.objects.all().order_by("-created_at")
        paginator = self.pagination_class()
        page = paginator.paginate_queryset(qs, request, view=self)
        serializer = UserSerializer(page, many=True)
        return paginator.get_paginated_response(serializer.data)
```

- **Line 28 / 32 / 48 / 71** · `@extend_schema(...)` feeds metadata straight into `drf-spectacular` so Swagger UI and Redoc document request/response shapes accurately.
- **Line 40** · `serializer.is_valid(raise_exception=True)` triggers DRF `ValidationError` → `custom_exception_handler` returns HTTP `400` automatically if input is invalid.
- **Line 73** · Plain `APIView` does *not* paginate automatically like DRF's generic views—so `UserListView` manually instantiates `DefaultPagination`, slices the queryset, serializes that page, and calls `get_paginated_response`.

## If it didn't work

| You see | It means | Fix |
| --- | --- | --- |
| `404` `plan_missing` when calling `create_user` | `seed_plans` was never run, so the Free plan does not exist. | Run `python manage.py seed_plans`. Because of `@transaction.atomic`, no half-created user was saved. |
| Sending `{"role": "admin"}` in `PATCH /api/v1/users/me/` does nothing | Both `ProfileUpdateSerializer` and `update_profile` ignore fields outside `first_name`/`last_name`. | Intentional mass-assignment defense. |

## Quiz

1. If `enroll_in_free_plan(user)` fails inside `apps/users/services.py:42`, does the new `User` stay in PostgreSQL? Why or why not?
2. Why does `update_profile` check `allowed = {"first_name", "last_name"}` even though `ProfileUpdateSerializer` already restricts fields?
3. What happens to a user's existing logged-in JWT sessions when they call `change_password`?

---

**Previous:** [4.1 · Custom User, Manager, Signals, and Admin](01-custom-user-manager-and-admin.md) · **Next:** [4.3 · Auth Models and Custom JWT Claims](03-auth-models-and-jwt-claims.md)

<details><summary>Quiz answers</summary>

1. No. `create_user` is decorated with `@transaction.atomic`, so any uncaught exception inside it triggers a database rollback, undoing the `User` insert too.
2. Defense in depth: `services.py` can be called directly from Python, CLI commands, or future views that might not use `ProfileUpdateSerializer`. Keeping the allow-list in the service prevents accidental mass-assignment from any caller.
3. Nothing—`change_password` updates `user.password` and `updated_at` only; it does not revoke `UserSession` rows or blacklist existing refresh tokens.

</details>
