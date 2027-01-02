# 4.1 · Custom User, Manager, and Admin

**Time:** 25 minutes · **Before this:** [Part 3 Index](../03-common-building-blocks/README.md) · **Part:** [Part 4](README.md)

**You will learn:**
- Why Django projects replace the built-in `username`-based user with a custom `User` model right from migration 0001.
- How `User`, `UserManager`, and `UserRole` work together.
- Why `is_staff` and `role` are separate fields (and how `UserAdmin` exposes them).
- What `apps/users/signals.py` does today (spoiler: reserved placeholder).

## Read

Django's default `User` expects a `username` and uses an integer ID (`1, 2, 3...`). Most SaaS apps want **email login** and **UUID primary keys**. That is why `config/settings/base.py:41` sets:

```python
AUTH_USER_MODEL = "users.User"
```

Every other app references `settings.AUTH_USER_MODEL` instead of importing `User` directly—like writing "use whatever ID card the building picked" instead of hardcoding one brand.

Where the analogy stops: changing `AUTH_USER_MODEL` *after* running initial migrations in production is famously painful in Django, which is why this repo defines `users.User` before anything else (`apps/users/migrations/0001_initial.py`).

### Two separate concepts: Django Admin access vs API role

- `is_staff` / `is_superuser` — used by Django's built-in `/admin/` site.
- `role` (`"admin"`, `"staff"`, `"customer"`) — used by this API's RBAC classes (`IsAdmin`, `IsStaffOrAbove`).

`UserManager.create_superuser()` sets **both** (`role="admin"`, `is_staff=True`, `is_superuser=True`, `is_verified=True`).

## Do

1. Open `apps/users/models.py`, `apps/users/managers.py`, `apps/users/admin.py`, `apps/users/apps.py`, and `apps/users/signals.py`.
2. Check how `apps/users/apps.py` imports `signals` inside `ready()`.
3. Notice `apps/users/migrations/0001_initial.py` exists (created from these models).

## Check

Verify in the files you opened:
- `User` inherits from three classes: `AbstractBaseUser`, `PermissionsMixin`, and `BaseModel`.
- `USERNAME_FIELD = "email"` and `REQUIRED_FIELDS = []`, so `createsuperuser` prompts only for email and password.
- `signals.py` contains only a docstring and comments (no active `@receiver` signal handlers yet).

## Line by line

### Piece 1 — `apps/users/models.py`

<!-- source: apps/users/models.py:13-61 -->
```python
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

- **Lines 13–16:** `models.TextChoices` gives safe string enum values (`"admin"`, `"staff"`, `"customer"`) plus human labels for Django Admin dropdowns.
- **Line 19:** `AbstractBaseUser` supplies `password`, `last_login`, hashing (`set_password`/`check_password`). `PermissionsMixin` supplies `is_superuser`, `groups`, `user_permissions`. `BaseModel` supplies UUID `id`, `created_at`, `updated_at`.
- **Line 28:** `unique=True` enforces one account per email at the PostgreSQL level (important even when `create_user` checks first, in case two requests race!).
- **Line 37:** Notice `User` has **both** `last_login` (from `AbstractBaseUser`, updated by SimpleJWT's `UPDATE_LAST_LOGIN=True`) **and** `last_login_at` (updated explicitly by `mark_logged_in()` in `LoginView`).
- **Lines 58–61:** `update_fields=["last_login_at", "updated_at"]` writes only those two columns instead of overwriting concurrent updates to other columns like `first_name`.

### Piece 2 — `apps/users/managers.py`

<!-- source: apps/users/managers.py:9-39 -->
```python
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

- **Line 17:** `.lower()` normalizes the entire email (Django's built-in `normalize_email` only lowercases the domain part after `@`, so `.lower()` ensures `Ada@Example.com` and `ada@example.com` don't create duplicates!).
- **Line 19:** `set_password()` hashes the password with Argon2 (from `PASSWORD_HASHERS`). Never assign `user.password = password` directly—that would store plaintext!
- **Lines 30–34:** Superusers default to `is_verified=True` and `role="admin"` so they can immediately log in to both `/admin/` and staff API endpoints.

### Piece 3 — `apps/users/admin.py` & `apps/users/apps.py`

<!-- source: apps/users/admin.py:10-32 -->
```python
@admin.register(User)
class UserAdmin(DjangoUserAdmin):
    list_display = ("email", "role", "is_active", "is_verified", "created_at")
    list_filter = ("role", "is_active", "is_verified")
    search_fields = ("email", "first_name", "last_name")
    ordering = ("-created_at",)
    readonly_fields = ("id", "created_at", "updated_at", "last_login_at", "last_login")
    fieldsets = (
        (None, {"fields": ("id", "email", "password")}),
        ("Personal", {"fields": ("first_name", "last_name")}),
        ("Role & status", {"fields": ("role", "is_active", "is_verified", "is_staff", "is_superuser")}),
        ("Permissions", {"fields": ("groups", "user_permissions")}),
        ("Timestamps", {"fields": ("created_at", "updated_at", "last_login_at", "last_login")}),
    )
    add_fieldsets = (
        (
            None,
            {
                "classes": ("wide",),
                "fields": ("email", "password1", "password2", "role", "is_active", "is_verified"),
            },
        ),
    )
```

- **Lines 17–32:** Overrides `fieldsets`, `add_fieldsets`, and `ordering` because Django's built-in `DjangoUserAdmin` expects a `username` column that no longer exists!

<!-- source: apps/users/apps.py:4-9 -->
```python
class UsersConfig(AppConfig):
    name = "apps.users"
    verbose_name = "Users"

    def ready(self) -> None:  # pragma: no cover
        from . import signals  # noqa: F401
```

- **Lines 8–9:** Imports `apps/users/signals.py` on startup so future `@receiver` decorators register automatically.

## If it didn't work

| You see | It means | Fix |
|---|---|---|
| `AttributeError: 'User' object has no attribute 'username'` | Old Django code or snippet assumed default `User`. | Use `user.email` instead (`USERNAME_FIELD = "email"`). |
| `User.objects.create_user(...)` user has no Free subscription | `UserManager.create_user()` only creates the `users_user` row! | Free plan auto-enrollment happens in `apps/users/services.py:create_user()`, not in the model manager (see `tests/test_subscriptions.py:25-29`). |
| Admin login works, yet `/api/v1/users/` returns 403 | `is_staff=True` grants `/admin/`, while `/api/v1/users/` checks `role in {"admin", "staff"}`. | Update `user.role` in Django Admin under "Role & status". |

## Quiz

1. Why does `UserManager._create_user()` call `.lower()` *after* `self.normalize_email(email)`?
2. Why does `UserAdmin` override `ordering`, `fieldsets`, and `add_fieldsets` from `DjangoUserAdmin`?
3. What is the difference between creating a user via `User.objects.create_user()` versus `apps.users.services.create_user()`?

---

**Previous:** [Part 4 Index](README.md) · **Next:** [4.2 · User selectors, services, and endpoints](02-user-selectors-services-and-endpoints.md)

<details><summary>Quiz answers</summary>

1. Django's `normalize_email()` only lowercases the domain part after `@`. Calling `.lower()` guarantees the entire address is lowercased so `User@Example.com` and `user@example.com` are treated as the same account.
2. Django's default `UserAdmin` references a `username` field that doesn't exist on this custom email-keyed `User` model.
3. `User.objects.create_user()` only writes the `User` row. `apps.users.services.create_user()` checks for duplicate emails (raising `Conflict`), creates the user, AND auto-enrolls them in the `Free` plan inside `@transaction.atomic`.

</details>
