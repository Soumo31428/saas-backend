# 3.1 · Base Models, Utils, and Validators

**Time:** 25 minutes · **Before this:** [Part 2 Index](../02-config-and-runtime/README.md) · **Part:** [Part 3](README.md)

**You will learn:**
- How Django abstract base models prevent duplicating `id`, `created_at`, and `updated_at` across tables.
- How `client_ip()` handles reverse proxies (`X-Forwarded-For`).
- Every rule enforced by `validate_strong_password()`.

## Read

Think of `apps/common/models.py` like a **printed form template** with the ID box and date stamps pre-printed in the header. Every form in the company (`User`, `Plan`, `Subscription`, `APIKey`, `RequestLog`, `DailyUsage`, tokens, sessions) inherits from `BaseModel`, yet Django creates **no database table** for `BaseModel` itself because `abstract = True`.

Where the analogy stops: in Python class inheritance, child models actually copy those column definitions into their **own** PostgreSQL tables (`users_user`, `api_keys_api_key`, etc.)—no extra SQL joins are required to read `created_at`.

### Utilities overview (`apps/common/`)

| File | Symbol | Used by |
|---|---|---|
| `apps.py` | `CommonConfig` | Registers `apps.common` in Django |
| `models.py` | `UUIDModel`, `TimeStampedModel`, `BaseModel` | All concrete models across `users`, `authentication`, `subscriptions`, `api_keys`, `analytics` |
| `utils.py` | `generate_secure_token`, `hash_token`, `constant_time_compare`, `client_ip` | `authentication`, `api_keys`, `analytics` |
| `validators.py` | `validate_strong_password` | `RegistrationSerializer`, `PasswordResetConfirmSerializer`, `ChangePasswordSerializer` |

Notice something subtle! `config/settings/base.py:161-169` defines Django's four built-in `AUTH_PASSWORD_VALIDATORS`, which Django Admin and `createsuperuser` use:
- `UserAttributeSimilarityValidator` — rejects passwords too close to your email or name.
- `MinimumLengthValidator` (`min_length: 10`) — rejects short passwords.
- `CommonPasswordValidator` — rejects well-known passwords like `password123`.
- `NumericPasswordValidator` — rejects all-digit passwords.

Meanwhile, the **API** serializers call `validate_strong_password()` from `apps/common/validators.py` (10+ chars, letter, digit, special char) directly — so the API and Django Admin enforce slightly different rules!

## Do

1. Open `apps/common/models.py`, `apps/common/utils.py`, and `apps/common/validators.py`.
2. Test the exact regex rules from `validate_strong_password()` mentally (and optionally in Python without importing Django):

```powershell
python -c "import re; checks = [('short', 'Ab1!'), ('no_digit', 'Abcdefghi!'), ('no_sym', 'Abcdefgh12'), ('ok', 'StrongPass!123')]; print([(k, len(p)>=10, bool(re.search(r'[A-Za-z]', p)), bool(re.search(r'\d', p)), bool(re.search(r'[^\w\s]', p))) for k, p in checks])"
```

## Check

You should see (standard Python `re`):
- `('short', False, True, True, True)` -> fails length check
- `('no_digit', True, True, False, True)` -> fails digit check
- `('no_sym', True, True, True, False)` -> fails special character check
- `('ok', True, True, True, True)` -> passes all four checks!

## Line by line

### Piece 1 — `apps/common/models.py`

<!-- source: apps/common/models.py:9-32 -->
```python
class UUIDModel(models.Model):
    """Abstract model with a UUID4 primary key. Use for all user-facing entities."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)

    class Meta:
        abstract = True


class TimeStampedModel(models.Model):
    """Abstract model providing `created_at` and `updated_at` timestamps."""

    created_at = models.DateTimeField(auto_now_add=True, db_index=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        abstract = True


class BaseModel(UUIDModel, TimeStampedModel):
    """Convenience base for entities that need both UUID PK and timestamps."""

    class Meta:
        abstract = True
```

- **Line 12:** Passes `uuid.uuid4` **without parentheses**! If you wrote `default=uuid.uuid4()`, Python would generate ONE UUID when the module loads and reuse it for every row (crashing immediately on duplicate PK).
- **Line 21:** `auto_now_add=True` sets `created_at` once on insert, and `db_index=True` speeds up `ORDER BY -created_at` queries and `RequestLog` date windows.
- **Line 22:** `auto_now=True` updates `updated_at` automatically when `.save()` runs (note: bulk `.update(...)` calls bypass `auto_now=True`, so services sometimes pass `update_fields=[..., "updated_at"]` or skip it—keep an eye on `mark_used()` in `api_keys` and `F()` updates in `subscriptions`!).
- **Line 28:** Multiple inheritance gives concrete models `id`, `created_at`, and `updated_at` in one clean line (`class User(..., BaseModel):`).

### Piece 2 — `apps/common/utils.py` (IP extraction)

*(Lines 9–21 were walked through in Lesson 1.3.)*

<!-- source: apps/common/utils.py:24-29 -->
```python
def client_ip(request) -> str:
    """Best-effort client IP extraction respecting X-Forwarded-For."""
    xff = request.META.get("HTTP_X_FORWARDED_FOR")
    if xff:
        return xff.split(",")[0].strip()
    return request.META.get("REMOTE_ADDR", "")
```

- **Line 26:** Django prefixes incoming HTTP headers with `HTTP_` and uppercases them, so the header `X-Forwarded-For` arrives in `request.META["HTTP_X_FORWARDED_FOR"]`.
- **Lines 27–28:** Behind Nginx or a load balancer, `X-Forwarded-For` looks like `"203.0.113.5, 10.0.0.1"`. Taking index `[0]` picks the leftmost (original client) IP. **Security note:** as the docstring warns ("Best-effort"), clients can spoof `X-Forwarded-For` if your proxy doesn't overwrite or sanitize it—so never use `client_ip()` for high-trust security decisions alone; it's used only for `UserSession` and `RequestLog` audit trails.

### Piece 3 — `apps/common/validators.py` & `config/settings/base.py` password settings

<!-- source: config/settings/base.py:156-169 -->
```python
PASSWORD_HASHERS = [
    "django.contrib.auth.hashers.Argon2PasswordHasher",
    "django.contrib.auth.hashers.PBKDF2PasswordHasher",
]

AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {
        "NAME": "django.contrib.auth.password_validation.MinimumLengthValidator",
        "OPTIONS": {"min_length": 10},
    },
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]
```

- **Lines 156–159:** New passwords are always hashed with **Argon2** (the first entry). Keeping `PBKDF2PasswordHasher` second lets Django still verify older hashes if you ever migrate legacy accounts.

<!-- source: apps/common/validators.py:9-18 -->
```python
def validate_strong_password(password: str) -> None:
    """Enforce: 10+ chars, at least one letter, one digit, one special char."""
    if len(password) < 10:
        raise ValidationError("Password must be at least 10 characters.")
    if not re.search(r"[A-Za-z]", password):
        raise ValidationError("Password must contain a letter.")
    if not re.search(r"\d", password):
        raise ValidationError("Password must contain a digit.")
    if not re.search(r"[^\w\s]", password):
        raise ValidationError("Password must contain a special character.")
```

- **Line 17:** `[^\w\s]` means "any character that is NOT a word char (`a-z`, `A-Z`, `0-9`, `_`) and NOT whitespace." Notice that an underscore `_` does **not** count as a special character under `\w`!
- **Line 12 (etc.):** Raises Django's `ValidationError` (not DRF's), which DRF automatically converts into a field-level error when called inside a serializer's `validate_<field>()` method.

## If it didn't work

| You see | It means | Fix |
|---|---|---|
| A password with `_` like `MyPass_1234` is rejected | Regex `\w` includes underscore `_`, so `[^\w\s]` doesn't treat `_` as a symbol. | Use punctuation like `!`, `@`, `#`, `$`, or `-`. |
| Expecting `apps_common_basemodel` table in Postgres | `abstract = True` prevents creating a table. | Look at concrete tables like `users_user` and `api_keys_api_key` instead. |
| `updated_at` doesn't change after `.update(...)` | Django QuerySet `.update()` executes SQL directly without calling `Model.save()`. | Expected Django behavior; only `save()` triggers `auto_now=True`. |

## Quiz

1. Why does `UUIDModel.id` specify `default=uuid.uuid4` instead of `default=uuid.uuid4()`?
2. Does `validate_strong_password("StrongPass_123")` pass or fail? Why?
3. Why does `client_ip()` say "Best-effort" in its docstring?

---

**Previous:** [Part 3 Index](README.md) · **Next:** [3.2 · Exceptions, responses, and pagination](02-exceptions-responses-and-pagination.md)

<details><summary>Quiz answers</summary>

1. Passing the function object `uuid.uuid4` tells Django to call it freshly for every new row. Adding `()` would evaluate it once at import time and assign the same UUID to every record.
2. It fails! In regex, `\w` includes letters, digits, **and** underscore `_`, so `[^\w\s]` does not consider `_` a special character.
3. Because without a trusted reverse proxy stripping/overwriting incoming `X-Forwarded-For` headers, a client can send a fake header value in the request.

</details>
