# 4.2 · User Selectors, Services, and Endpoints

**Time:** 25 minutes · **Before this:** [4.1 · Custom User, Manager, and Admin](01-custom-user-manager-and-admin.md) · **Part:** [Part 4](README.md)

**You will learn:**
- How `apps/users/selectors.py` and `services.py` handle user creation, profile patches, and password changes.
- Why `enroll_in_free_plan` is imported lazily inside `create_user()`.
- All three `/api/v1/users/` endpoints and their response shapes.

## Read

Here is the exact contract of `apps/users/urls.py`:

| Method | Full URL | View | Auth / Role | Response wrapper |
|---|---|---|---|---|
| `GET` | `/api/v1/users/me/` | `MeView.get` | `IsAuthenticated` | `success(UserSerializer)` |
| `PATCH` | `/api/v1/users/me/` | `MeView.patch` | `IsAuthenticated` | `success(UserSerializer, "Profile updated.")` |
| `POST` | `/api/v1/users/me/change-password/` | `ChangePasswordView.post` | `IsAuthenticated` | `success(message="Password changed.")` |
| `GET` | `/api/v1/users/` | `UserListView.get` | `IsStaffOrAbove` | `DefaultPagination` (no `success` wrapper!) |

### Why the lazy import inside `create_user()`?

`apps/users/services.py` needs `enroll_in_free_plan` from `apps/subscriptions/services.py`, while `subscriptions` depends on `User`. Putting `from apps.subscriptions.services import enroll_in_free_plan` *inside* the function body avoids circular-import errors at module load time!

> **How this repo uses serializers**
> - *Usually in tutorials:* A `ModelSerializer` validates input **and** calls `serializer.save()` to write to the database.
> - *In this repo:* Serializers **never** call `.save()`. They come in four styles:
>   1. **Read-only `ModelSerializer`** (`read_only_fields = fields`) — shapes safe output (`UserSerializer`, `PlanSerializer`, `UsageQuotaSerializer`, `SubscriptionSerializer`, `APIKeySerializer`).
>   2. **Input-only `serializers.Serializer`** — checks JSON input and passes `validated_data` to `services.py` (`ProfileUpdateSerializer`, `ChangePasswordSerializer`, `RegistrationSerializer`, `LogoutSerializer`, `EmailVerificationSerializer`, `SubscribeSerializer`, `APIKeyCreateSerializer`).
>   3. **Docs-only `serializers.Serializer`** — lives in `apps/dashboard/serializers.py` purely for `@extend_schema(...)` OpenAPI docs; views return selector dicts directly.
>   4. **Subclassed library serializer** — `CustomTokenObtainPairSerializer` extends SimpleJWT in `apps/authentication/tokens.py` and is re-exported in `apps/authentication/serializers.py:9`.
> - *Why:* Keeping all writes in `services.py` lets views, Celery tasks, and CLI commands reuse the exact same business rules.

### Tiny edge case to spot

Look at `update_profile()` below: if a caller calls `update_profile(user, first_name=None)` directly from Python (not via `ProfileUpdateSerializer`, which rejects `null`), it skips `setattr` but still includes `"first_name"` in `update_fields` (harmlessly writing the old value back).

## Do

1. Open `apps/users/selectors.py`, `apps/users/services.py`, `apps/users/serializers.py`, `apps/users/urls.py`, and `apps/users/views.py`.
2. Notice which endpoints are covered in `tests/`: `GET /api/v1/users/me/` is called in `tests/test_api_keys.py`, while `PATCH /users/me/`, `POST /users/me/change-password/`, and `GET /users/` have **no dedicated test file yet**!

## Check

Verify all three points against the files you opened:
- `UserSerializer` sets `read_only_fields = fields` — it never writes data and never includes `password`.
- `ChangePasswordSerializer` calls `validate_strong_password(value)`.
- `UserListView` orders users by `-created_at` and uses `DefaultPagination`.

## Line by line

### Piece 1 — `apps/users/selectors.py`

<!-- source: apps/users/selectors.py:1-12 -->
```python
"""Read-side queries for users."""
from __future__ import annotations

from .models import User


def get_user_by_email(email: str) -> User | None:
    return User.objects.filter(email__iexact=email.strip()).first()


def get_active_user_by_id(user_id) -> User | None:
    return User.objects.filter(id=user_id, is_active=True).first()
```

- **Line 8:** `email__iexact` performs a case-insensitive lookup after stripping whitespace — matching `UserManager`'s lowercasing.
- **Line 12:** Note `get_active_user_by_id` is available as a helper (currently unused by views).

### Piece 2 — `apps/users/services.py`

<!-- source: apps/users/services.py:18-63 -->
```python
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

- **Line 18:** `@transaction.atomic` means if `enroll_in_free_plan(user)` fails (for example, if `seed_plans` was never run and the `free` plan is missing!), PostgreSQL rolls back creating the `User` row too. No half-created orphan users!
- **Line 20:** The bare `*` forces keyword arguments (`create_user(email=..., password=...)`) so callers can't accidentally swap `first_name` and `last_name`.
- **Line 48:** Whitelisting `allowed = {"first_name", "last_name"}` blocks **mass-assignment attacks** (even if someone sends `{"role": "admin", "is_superuser": true}`, it is ignored!).
- **Lines 58–63:** Checks `current_password` with `user.check_password(...)` before hashing `new_password`. Note that changing the password does **not** automatically blacklist existing JWT refresh tokens or revoke active `UserSession` rows—a common security enhancement to keep in mind.

### Piece 3 — `apps/users/serializers.py` & `apps/users/views.py`

<!-- source: apps/users/serializers.py:9-44 -->
```python
class UserSerializer(serializers.ModelSerializer):
    """Public-safe user representation."""

    full_name = serializers.CharField(read_only=True)

    class Meta:
        model = User
        fields = (
            "id",
            "email",
            "first_name",
            "last_name",
            "full_name",
            "role",
            "is_verified",
            "is_active",
            "created_at",
            "last_login_at",
        )
        read_only_fields = fields


class ProfileUpdateSerializer(serializers.Serializer):
    first_name = serializers.CharField(max_length=120, required=False, allow_blank=True)
    last_name = serializers.CharField(max_length=120, required=False, allow_blank=True)


class ChangePasswordSerializer(serializers.Serializer):
    current_password = serializers.CharField(write_only=True)
    new_password = serializers.CharField(write_only=True, min_length=10)

    def validate_new_password(self, value: str) -> str:
        from apps.common.validators import validate_strong_password

        validate_strong_password(value)
        return value
```

- **Lines 37–38:** `write_only=True` prevents DRF from ever echoing passwords back in serialized responses or OpenAPI response schemas.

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

- **Lines 39–42:** Notice the clean 4-line DRF view rhythm used throughout this repo:
  1. `serializer = ...(data=request.data)`
  2. `serializer.is_valid(raise_exception=True)`
  3. Call `services.<action>(...)`
  4. Return `success(...)`
- **Line 73:** `UserListView` queries `User.objects.all()` directly (a simple read). Remember `IsStaffOrAbove` ensures ordinary customers receive `403`.

## If it didn't work

| You see | It means | Fix |
|---|---|---|
| `POST /api/v1/auth/register/` fails with `404 plan_missing` | `seed_plans` hasn't been run yet, so `create_user()` rolled back the new user! | Run `python manage.py seed_plans` (Docker `entrypoint.sh` runs this automatically). |
| Sending `{"role": "admin"}` to `PATCH /users/me/` returns `200` yet `role` didn't change | Both `ProfileUpdateSerializer` and `update_profile()` ignore fields outside `first_name`/`last_name`. | Expected security protection against mass assignment! |
| Changing password keeps an old device logged in | `change_password()` only updates `password` and `updated_at`. | It does not revoke `UserSession` rows or blacklist refresh tokens. |

## Quiz

1. If `enroll_in_free_plan(user)` raises `NotFound("Free plan is not configured.")`, does the new `User` row stay saved in PostgreSQL? Why?
2. How does `update_profile()` defend against a customer sending `{"role": "admin"}` even if someone calls it straight from Python without the serializer?
3. Which security action does `change_password()` **not** perform automatically after changing a password?

---

**Previous:** [4.1 · Custom User, Manager, and Admin](01-custom-user-manager-and-admin.md) · **Next:** [4.3 · Auth models and JWT claims](03-auth-models-and-jwt-claims.md)

<details><summary>Quiz answers</summary>

1. No. `create_user()` is decorated with `@transaction.atomic`, so PostgreSQL rolls back the `User` insert if `enroll_in_free_plan(user)` raises an exception.
2. It checks `if key in allowed and value is not None:` where `allowed = {"first_name", "last_name"}`, silently ignoring any other keys such as `role` or `is_superuser`.
3. It does not revoke existing `UserSession` rows or blacklist existing JWT refresh tokens, so an attacker holding an old refresh token could still refresh until it expires or is manually revoked.

</details>
