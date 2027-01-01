# 4.1 · Custom User, Manager, Signals, and Admin

**Time:** 30 min · **Before this:** [Part 4 Index](README.md) · **Part:** [Part 4](README.md)

**You will learn:**
- Why SaaS apps replace Django's default username-based user model with an email-keyed UUID `User`
- How `UserManager` normalizes emails, hashes passwords, and creates superusers
- How `admin.py` exposes `User` safely in Django admin and why `signals.py` exists as a placeholder

## Read

Django ships with a built-in user table that uses a `username` column and sequential integer IDs (`1, 2, 3`). Most SaaS products prefer logging in with an **email address** and hiding user counts behind **UUIDs**. That is why `config/settings/base.py:41` sets `AUTH_USER_MODEL = "users.User"`.

`User` inherits from **three** classes at once:

1. `AbstractBaseUser` — gives password hashing (`set_password`, `check_password`), `password` field, and `last_login`.
2. `PermissionsMixin` — gives `is_superuser`, `groups`, and `user_permissions` (used by Django admin).
3. `BaseModel` (`apps/common/models.py`) — gives UUID `id`, `created_at`, and `updated_at`.

To create users cleanly via `User.objects.create_user(...)` and `manage.py createsuperuser`, Django delegates to a custom **manager** (`UserManager`). Notice `UserManager` defines `role="customer"`, `is_staff=False`, `is_verified=False` for regular users (wait: `is_verified` defaults to `False` on the model field) and `role="admin"`, `is_staff=True`, `is_superuser=True`, `is_verified=True` for superusers!

Meanwhile, `apps/users/signals.py` is currently just a reserved 5-line stub imported by `UsersConfig.ready()`—Django **signals** are event hooks (like "run this function whenever a `User` is saved"), left ready for future features such as audit logging.

## Do

1. Read `apps/users/models.py` and `apps/users/managers.py` below.
2. Open `apps/users/admin.py` and note which fields are marked `readonly_fields` (especially `id`, timestamps) and how `add_fieldsets` separates user creation from editing.
3. Also open `apps/users/signals.py` (just 5 lines) to confirm it registers no active handlers yet.

## Check

You can trace the difference between:
- `role` (`"customer"`, `"staff"`, `"admin"` — drives DRF's `IsAdmin` / `IsStaffOrAbove`)
- `is_staff` (boolean — drives access to Django's `/admin/` web UI!)
- `is_superuser` (boolean — grants all Django admin permissions)
- `is_verified` (boolean — gates JWT login!)

## Line by line

### Piece 1: `apps/users/models.py`

<!-- source: apps/users/models.py:1-61 -->
```python
"""Custom User model: email-keyed, UUID PK, role-aware."""
from __future__ import annotations

from django.contrib.auth.models import AbstractBaseUser, PermissionsMixin
from django.db import models
from django.utils import timezone

from apps.common.models import BaseModel

from .managers import UserManager


class UserRole(models.TextChoices):
    ADMIN = "admin", "Admin"
    STAFF = "staff", "Staff"
    CUSTOMER = "customer", "Customer"


class User(AbstractBaseUser, PermissionsMixin, BaseModel):
    """SaaS user.

    - UUID primary key (inherited from BaseModel).
    - Email is the unique identifier.
    - `role` drives RBAC permission classes.
    - `is_verified` gates access to verified-only endpoints.
    """

    email = models.EmailField(unique=True, db_index=True)
    first_name = models.CharField(max_length=120, blank=True)
    last_name = models.CharField(max_length=120, blank=True)
    role = models.CharField(
        max_length=16, choices=UserRole.choices, default=UserRole.CUSTOMER, db_index=True
    )
    is_active = models.BooleanField(default=True)
    is_verified = models.BooleanField(default=False, db_index=True)
    is_staff = models.BooleanField(default=False)
    last_login_at = models.DateTimeField(null=True, blank=True)

    objects = UserManager()

    USERNAME_FIELD = "email"
    REQUIRED_FIELDS: list[str] = []

    class Meta:
        db_table = "users_user"
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["role", "is_active"]),
        ]

    def __str__(self) -> str:
        return self.email

    @property
    def full_name(self) -> str:
        return f"{self.first_name} {self.last_name}".strip()

    def mark_logged_in(self) -> None:
        """Update last_login_at; call from authentication services."""
        self.last_login_at = timezone.now()
        self.save(update_fields=["last_login_at", "updated_at"])
```

- **Lines 13–16** · `TextChoices` gives named constants (`UserRole.ADMIN`) backed by readable DB strings (`"admin"`).
- **Line 28** · `unique=True` enforces uniqueness inside PostgreSQL itself (not just Python), preventing race-condition duplicate emails.
- **Lines 41–42** · Tells Django `email` is the login identifier (`USERNAME_FIELD`) and `createsuperuser` should ask for no extra required fields beyond email and password.
- **Lines 47–49** · Composite index on `("role", "is_active")` speeds up queries filtering active admins/staff.
- **Lines 58–61** · `update_fields=["last_login_at", "updated_at"]` updates only those two columns instead of rewriting the whole row (and includes `"updated_at"` explicitly because `auto_now` only fires on listed fields!).

### Piece 2: `apps/users/managers.py`

<!-- source: apps/users/managers.py:1-39 -->
```python
"""Custom manager for the email-keyed User model."""
from __future__ import annotations

from typing import Any

from django.contrib.auth.base_user import BaseUserManager


class UserManager(BaseUserManager):
    """Manager that uses email instead of username."""

    use_in_migrations = True

    def _create_user(self, email: str, password: str | None, **extra: Any):
        if not email:
            raise ValueError("Email is required.")
        email = self.normalize_email(email).lower()
        user = self.model(email=email, **extra)
        user.set_password(password)
        user.save(using=self._db)
        return user

    def create_user(self, email: str, password: str | None = None, **extra: Any):
        extra.setdefault("role", "customer")
        extra.setdefault("is_staff", False)
        extra.setdefault("is_superuser", False)
        return self._create_user(email, password, **extra)

    def create_superuser(self, email: str, password: str | None = None, **extra: Any):
        extra.setdefault("role", "admin")
        extra.setdefault("is_staff", True)
        extra.setdefault("is_superuser", True)
        extra.setdefault("is_active", True)
        extra.setdefault("is_verified", True)
        if extra.get("is_staff") is not True:
            raise ValueError("Superuser must have is_staff=True.")
        if extra.get("is_superuser") is not True:
            raise ValueError("Superuser must have is_superuser=True.")
        return self._create_user(email, password, **extra)
```

- **Line 17** · `self.normalize_email(email).lower()` lowercases both the domain (Django's helper) and the local part (`.lower()`), so `Alice@EXAMPLE.com` and `alice@example.com` collapse cleanly.
- **Line 19** · `user.set_password(password)` hashes the password using Argon2 (the first entry in `PASSWORD_HASHERS`). Never assign `user.password = raw_password` directly!
- **Lines 35–38** · Explicit safety guards ensuring nobody can accidentally create a superuser without `is_staff=True` and `is_superuser=True`.

## If it didn't work

| You see | It means | Fix |
| --- | --- | --- |
| Setting `user.role = "admin"` still denies access to `/admin/` | `/admin/` checks `is_staff`, whereas DRF `IsStaffOrAbove` checks `role`. | Keep both flags aligned when creating staff/admin accounts (`create_superuser` sets both). |
| Calling `User.objects.create(email=..., password="abc")` fails login | `.create()` bypasses `UserManager._create_user`, storing `"abc"` unhashed instead of Argon2. | Always use `User.objects.create_user(...)` or `apps.users.services.create_user(...)`. |

## Quiz

1. Why does `User.mark_logged_in()` pass `update_fields=["last_login_at", "updated_at"]` instead of just `["last_login_at"]`?
2. What is the difference between `User.is_staff` and `User.role == "staff"` in this repository?
3. Why does `UserManager._create_user` call `.lower()` *after* `self.normalize_email(email)`?

---

**Previous:** [Part 4 Index](README.md) · **Next:** [4.2 · User Selectors, Services, and Endpoints](02-user-selectors-services-and-endpoints.md)

<details><summary>Quiz answers</summary>

1. Django's `auto_now=True` on `updated_at` only updates the column during `.save(update_fields=...)` if `"updated_at"` is explicitly included in the list. Listing both also avoids accidentally overwriting concurrent changes to other fields.
2. `is_staff` is Django's built-in flag allowing login to `/admin/`. `role` is this project's RBAC field checked by `IsStaffOrAbove` / `IsAdmin` on API endpoints like `/api/v1/users/` and `/api/v1/dashboard/system/overview/`.
3. Django's `normalize_email` only lowercases the domain part (after `@`). Adding `.lower()` normalizes the entire address so `Alice@Example.com` and `alice@example.com` are stored identically.

</details>
