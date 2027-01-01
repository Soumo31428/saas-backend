# 3.1 · Base Models, Utils, and Validators

**Time:** 25 min · **Before this:** [Part 3 Index](README.md) · **Part:** [Part 3](README.md)

**You will learn:**
- How Django **abstract models** share UUID primary keys and timestamps without creating extra tables
- Why **constant-time comparison** matters when checking secret hashes
- How `client_ip` extracts IP addresses behind a reverse proxy (and its spoofing caveat)
- Every rule enforced by `validate_strong_password`

## Read

Instead of copy-pasting `id`, `created_at`, and `updated_at` into every database table across five apps, `apps/common/models.py` defines three **abstract models** (`class Meta: abstract = True`). Django does *not* create a database table for an abstract model—it simply copies those columns into every child model that inherits from it.

- **UUID primary keys** (`UUIDModel`): uses random 128-bit **UUID**s (`uuid.uuid4`) instead of sequential integers (`1, 2, 3`). Attackers cannot guess the next user ID or estimate how many customers you have by reading `/sessions/42/revoke/`.
- **Timestamps with an index** (`TimeStampedModel`): `auto_now_add=True` stamps creation time once; `db_index=True` adds a database **index** (like a book's index at the back) so queries filtering by `created_at` stay fast; `auto_now=True` updates `updated_at` on every `.save()` (note: queryset `.update(...)` bypasses `auto_now`!).
- **Constant-time comparison**: a regular Python `==` stops at the *first* mismatched character, taking nanoseconds less than a match on character 63. Over thousands of requests, an attacker can sometimes measure that tiny difference to guess a secret character by character. `hmac.compare_digest` always scans the whole length.

**Where the analogy stops being true:** Even with `hmac.compare_digest`, this repo already computes a SHA-256 hash first and narrows by prefix—so timing attacks are doubly hard here, yet using `compare_digest` stays great defense-in-depth practice.

## Do

Working directory: **repository root**.

1. Read `apps/common/models.py`, `apps/common/utils.py`, and `apps/common/validators.py` (all shown verbatim below).
2. Test your understanding of `validate_strong_password` in a plain Python REPL (copy the function only as a scratch test—uses only Python's standard library `re`!):
   - `"short!1"` → fails length (< 10)
   - `"onlyletters!"` → fails digit
   - `"letters1234"` → fails special character
   - `"StrongPass!123"` → passes
   - `"Has Space 123"` → wait, check line 17! Does a space match `[^\w\s]`? No! `\s` excludes whitespace, so spaces do **not** count as special characters.

## Check

- You can explain why `apps/common/apps.py` exists even though `apps/common/models.py` creates zero database tables.
- Notice `apps/common/utils.py` passes `uuid.uuid4` **without parentheses** on line 12 of `models.py` (`default=uuid.uuid4`, not `default=uuid.uuid4()`). Calling it with parentheses would freeze *one* UUID at startup and reuse it for every row!

## Line by line

### Piece 1: `apps/common/models.py`

<!-- source: apps/common/models.py:1-32 -->
```python
"""Reusable abstract model bases."""
from __future__ import annotations

import uuid

from django.db import models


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

- **Line 12** · `default=uuid.uuid4` passes the function itself so Django generates a fresh UUID per new row. `editable=False` hides it from Django admin forms.
- **Line 21** · `db_index=True` on `created_at` speeds up `ordering = ["-created_at"]` and date-range analytics queries.
- **Lines 28–32** · Multiple inheritance combines both abstract bases. Every model in `users`, `authentication`, `subscriptions`, `api_keys`, and `analytics` inherits `BaseModel`.

### Piece 2: `apps/common/utils.py`

<!-- source: apps/common/utils.py:1-29 -->
```python
"""General-purpose helpers."""
from __future__ import annotations

import hashlib
import hmac
import secrets


def generate_secure_token(num_bytes: int = 32) -> str:
    """Generate a URL-safe random token (e.g., for email verification)."""
    return secrets.token_urlsafe(num_bytes)


def hash_token(token: str) -> str:
    """SHA-256 hash of a token for safe DB storage."""
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def constant_time_compare(a: str, b: str) -> bool:
    """Timing-attack-resistant string equality check."""
    return hmac.compare_digest(a.encode("utf-8"), b.encode("utf-8"))


def client_ip(request) -> str:
    """Best-effort client IP extraction respecting X-Forwarded-For."""
    xff = request.META.get("HTTP_X_FORWARDED_FOR")
    if xff:
        return xff.split(",")[0].strip()
    return request.META.get("REMOTE_ADDR", "")
```

- **Lines 9–11** · Uses `secrets` (cryptographically secure randomness), never `random` (predictable!). 32 bytes = 256 bits of entropy, safe to place directly inside a URL query string.
- **Lines 14–16** · Encodes text to UTF-8 bytes and returns a 64-char hex SHA-256 digest.
- **Lines 19–21** · Encodes both strings to UTF-8 bytes (required by `hmac.compare_digest` for non-ASCII safety) and compares in constant time.
- **Lines 24–29** · Reads `X-Forwarded-For` (set by proxies like Nginx) and takes the first comma-separated IP. **Calm security caveat:** A client can *spoof* `X-Forwarded-For` unless a trusted proxy strips/overwrites it—so this value is fine for best-effort logging, **not** strict security bans without proxy configuration.

### Piece 3: `apps/common/validators.py`

<!-- source: apps/common/validators.py:1-18 -->
```python
"""Reusable validators."""
from __future__ import annotations

import re

from django.core.exceptions import ValidationError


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

- **Lines 11–18** · Returns `None` if valid, raises Django's `ValidationError` on the first failing rule. Notice underscore (`_`) is part of `\w`, so `Strong_Pass1` actually fails line 17 because `_` is excluded by `[^\w\s]`!
- **Note**: `base.py:161-169` also defines Django's `AUTH_PASSWORD_VALIDATORS` (used by `createsuperuser` and Django admin), whereas DRF serializers call `validate_strong_password` directly (so API endpoints apply these 4 rules, not `CommonPasswordValidator` or `UserAttributeSimilarityValidator`).

## If it didn't work

| You see | It means | Fix |
| --- | --- | --- |
| `Strong_Pass1` rejected for missing a special character | Regex `[^\w\s]` treats `_` as a word character (`\w`). | Use a symbol like `!`, `@`, `#`, or `-` (for example, `StrongPass!123`). |
| Expecting a table named `common_basemodel` in PostgreSQL | Abstract models (`abstract = True`) never generate database tables. | Columns appear directly inside `users_user`, `api_keys_api_key`, etc. |

## Quiz

1. What bug would happen if `apps/common/models.py:12` wrote `default=uuid.uuid4()` with parentheses?
2. Why does `client_ip` say "Best-effort" in its docstring?
3. What is the difference between `apps/common/validators.py` and `AUTH_PASSWORD_VALIDATORS` in `config/settings/base.py`?

---

**Previous:** [Part 3 Index](README.md) · **Next:** [3.2 · Exceptions, Error Envelopes, and Pagination](02-exceptions-responses-and-pagination.md)

<details><summary>Quiz answers</summary>

1. `uuid.uuid4()` would execute *once* when Python imports `models.py`, giving every new row the same default UUID and failing with a primary-key uniqueness error on the second insert.
2. Because any client can send a fake `X-Forwarded-For` HTTP header directly unless your reverse proxy strips or rewrites it. It is useful for logs/sessions, not absolute trust.
3. API serializers (`RegistrationSerializer`, `ChangePasswordSerializer`, `PasswordResetConfirmSerializer`) call `validate_strong_password` directly (4 rules). Django's built-in `AUTH_PASSWORD_VALIDATORS` (which adds common-password and similarity checks) are used by Django admin and `createsuperuser`, not those DRF serializers.

</details>
