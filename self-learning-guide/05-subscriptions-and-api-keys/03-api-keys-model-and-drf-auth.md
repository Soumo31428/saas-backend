# 5.3 · API Key Model and DRF Auth Class

**Time:** 25 minutes · **Before this:** [5.2 · Subscription services, middleware, and API](02-subscription-services-middleware-and-api.md) · **Part:** [Part 5](README.md)

**You will learn:**
- How `APIKey` generates `sk_live_...` keys, displays a 12-character prefix, and stores only the SHA-256 hash.
- How `APIKeyAuthentication` authenticates requests from either `X-API-Key` or `Authorization: Api-Key`.
- Why `raise ... from None` hides raw header bytes, and how `request.auth` carries the `APIKey` object.
- How `apps/api_keys/schema.py` makes Swagger UI show the API-key lock icon.

## Read

> **How this repo uses DRF authentication**
> - *Usually in tutorials:* One auth backend (session cookies or JWT only).
> - *In this repo:* `REST_FRAMEWORK["DEFAULT_AUTHENTICATION_CLASSES"]` (`config/settings/base.py:191-194`) tries `JWTAuthentication` first, then `APIKeyAuthentication`. Both are stateless headers, and `APIKeyAuthentication` returns `(candidate.user, candidate)` so downstream code can inspect `request.auth` (or returns `None` when no API-key header is sent, so DRF falls through cleanly).

Think of an API key like a **luggage claim tag + tamper-proof fingerprint**:
- The user gets the full key once (`sk_live_<43 random chars>` — 51 chars total!).
- PostgreSQL saves only:
  - `prefix`: first 12 characters (e.g., `sk_live_a1b2`) — **indexed** for fast lookup and shown in UI lists so users recognize which key is which.
  - `key_hash`: 64-character SHA-256 hex digest of the full key.
- When a script calls the API with `X-API-Key: sk_live_...`:
  1. Slice the first 12 chars (`split_prefix`).
  2. Query active (`revoked_at IS NULL`) keys with that prefix (usually 1 row!).
  3. Compare `candidate.key_hash` against `compute_hash(plaintext)` using `constant_time_compare`.
  4. Reject disabled users (`not candidate.user.is_active`), stamp `last_used_at`, and return `(candidate.user, candidate)`.

### Two accepted headers

1. `X-API-Key: sk_live_<your_key>`
2. `Authorization: Api-Key sk_live_<your_key>`

If **neither** header is present, `authenticate()` returns `None`—DRF's signal meaning "this auth class doesn't apply; let other auth classes (or `AllowAny`) handle it." Notice how different that is from raising `AuthenticationFailed` (when a key *was* sent and is invalid/revoked).

## Do

1. Open `apps/api_keys/models.py`, `apps/api_keys/authentication.py`, `apps/api_keys/schema.py`, and `apps/api_keys/apps.py`.
2. Double-check the `prefix` length: `"sk_live_"` is 8 characters, so `PREFIX_LEN_FOR_DISPLAY = 12` keeps 4 random base64url chars (`64^4 = 16,777,216` possible prefixes — plenty to narrow DB candidates down to ~1 row!).
3. Test `generate_plaintext_key` logic in standard Python (illustrative example):

```powershell
python -c "import secrets; k = 'sk_live_' + secrets.token_urlsafe(32); print('len=', len(k), 'prefix=', k[:12])"
```

## Check

Output should show `len= 51` and a 12-char `prefix` starting with `sk_live_`. Notice **never** print or log a real production key in app code.

## Line by line

### Piece 1 — `apps/api_keys/models.py`

<!-- source: apps/api_keys/models.py:13-68 -->
```python
KEY_PREFIX = "sk_live_"
PREFIX_LEN_FOR_DISPLAY = 12  # e.g. "sk_live_a1b2"


class APIKey(BaseModel):
    """Hashed API key.

    The full key (`sk_live_xxx...`) is shown to the user exactly once at
    creation. We persist:
      - `prefix`: first 12 chars, for human identification
      - `key_hash`: SHA-256 of the full key, for authentication

    Authentication path looks up by prefix (indexed) and compares hash in
    constant time.
    """

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="api_keys"
    )
    name = models.CharField(max_length=120)
    prefix = models.CharField(max_length=16, db_index=True)
    key_hash = models.CharField(max_length=64, unique=True)
    last_used_at = models.DateTimeField(null=True, blank=True)
    revoked_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = "api_keys_api_key"
        ordering = ["-created_at"]
        indexes = [models.Index(fields=["user", "revoked_at"])]

    def __str__(self) -> str:
        return f"{self.name} ({self.prefix}...)"

    @property
    def is_active(self) -> bool:
        return self.revoked_at is None

    def mark_used(self) -> None:
        APIKey.objects.filter(pk=self.pk).update(last_used_at=timezone.now())

    def revoke(self) -> None:
        self.revoked_at = timezone.now()
        self.save(update_fields=["revoked_at", "updated_at"])


def generate_plaintext_key() -> str:
    """Generate a new opaque key, prefixed for identification."""
    return f"{KEY_PREFIX}{secrets.token_urlsafe(32)}"


def split_prefix(plaintext: str) -> str:
    return plaintext[:PREFIX_LEN_FOR_DISPLAY]


def compute_hash(plaintext: str) -> str:
    return hash_token(plaintext)
```

- **Line 13:** Why prefix keys with `sk_live_`? Both humans and automated secret scanners (like **gitleaks** in CI — see Part 7.2!) instantly spot leaked `sk_live_` keys in Git commits or logs.
- **Line 51:** `mark_used()` uses `.update(last_used_at=...)` directly instead of `.save()` so it doesn't overwrite concurrent updates to `revoked_at` or `name` (and runs a tiny single-column UPDATE).

### Piece 2 — `apps/api_keys/authentication.py`

<!-- source: apps/api_keys/authentication.py:21-71 -->
```python
class APIKeyAuthentication(authentication.BaseAuthentication):
    """Authenticates a request via an API key header."""

    keyword = "Api-Key"
    header_name = "HTTP_X_API_KEY"

    def authenticate(self, request: Request) -> tuple | None:
        plaintext = self._extract_key(request)
        if not plaintext:
            return None  # Fall through to other auth classes

        prefix = split_prefix(plaintext)
        provided_hash = compute_hash(plaintext)

        # Narrow candidates by indexed prefix, then compare hashes constant-time
        candidates = APIKey.objects.select_related("user").filter(
            prefix=prefix, revoked_at__isnull=True
        )
        for candidate in candidates:
            if constant_time_compare(candidate.key_hash, provided_hash):
                if not candidate.user.is_active:
                    raise exceptions.AuthenticationFailed("User account is disabled.")
                try:
                    candidate.mark_used()
                except Exception:  # pragma: no cover
                    logger.exception("Failed to update last_used_at for APIKey %s", candidate.id)
                # The 2nd tuple element is `auth` — surfaced as `request.auth`.
                # Downstream code can detect API-key auth via isinstance(request.auth, APIKey).
                return (candidate.user, candidate)

        raise exceptions.AuthenticationFailed("Invalid API key.")

    def authenticate_header(self, request: Request) -> str:
        return self.keyword

    def _extract_key(self, request: Request) -> str | None:
        # X-API-Key header
        value = request.META.get(self.header_name)
        if value:
            return value.strip()

        # Authorization: Api-Key xxx
        auth = authentication.get_authorization_header(request).split()
        if len(auth) == 2 and auth[0].decode("ascii").lower() == self.keyword.lower():
            try:
                return auth[1].decode("ascii")
            except UnicodeDecodeError:
                # `from None`: the decode error quotes the raw bytes the client
                # sent, which should not surface in an auth failure response.
                raise exceptions.AuthenticationFailed("Invalid API key header.") from None
        return None
```

- **Lines 44–47:** A failed `mark_used()` write logs the error without blocking an otherwise valid authenticated request.
- **Line 42:** Note `APIKeyAuthentication` checks `is_active`, **not** `is_verified` (unlike `LoginView`).
- **Lines 53–54:** Defining `authenticate_header()` tells DRF to reply with HTTP **`401 Unauthorized`** (not `403`) plus `WWW-Authenticate: Api-Key` when `AuthenticationFailed` is raised!
- **Lines 67–70:** `from None` drops Python's chained `UnicodeDecodeError`, ensuring raw malformed bytes from the header don't leak into logs or error messages.
- **Line 64 edge case:** Notice `auth[0].decode("ascii")` is *outside* the `try` block—if a client sent non-ASCII bytes in the auth *scheme name* itself (before the space), line 64 would raise an unhandled `UnicodeDecodeError` (`500`). Good sharp-eye detail!

### Piece 3 — `apps/api_keys/schema.py` & `apps.py`

<!-- source: apps/api_keys/schema.py:1-12 -->
```python
"""drf-spectacular extension registering APIKeyAuthentication in the schema."""
from __future__ import annotations

from drf_spectacular.extensions import OpenApiAuthenticationExtension


class APIKeyAuthScheme(OpenApiAuthenticationExtension):
    target_class = "apps.api_keys.authentication.APIKeyAuthentication"
    name = "APIKeyAuth"

    def get_security_definition(self, auto_schema):  # type: ignore[override]
        return {"type": "apiKey", "in": "header", "name": "X-API-Key"}
```

- **Lines 7–12:** Connects custom `APIKeyAuthentication` to the `APIKeyAuth` security scheme declared in `SPECTACULAR_SETTINGS` (`config/settings/base.py:254`). Loaded via `APIKeysConfig.ready()` in `apps/api_keys/apps.py`.

## If it didn't work

| You see | It means | Fix |
|---|---|---|
| Sending `Authorization: Api-Key sk_live_...` returns `401` | Either key is wrong/revoked, or user `is_active=False`, or key has extra whitespace. | Check active keys via `GET /api/v1/api-keys/` and compare `prefix` (first 12 chars). |
| Non-ASCII bytes in `Authorization:` scheme return `500` | Line 64 calls `auth[0].decode("ascii")` outside `try/except`. | Send pure ASCII headers (`Api-Key`). |
| Gitleaks CI flags a fake test key starting with `sk_live_` | Secret scanners flag Stripe-like `sk_live_` prefixes! | See `.gitleaks.toml` in Part 7.2 for how `sk_live_totallyfake` is allowlisted. |

## Quiz

1. Why does `APIKeyAuthentication.authenticate()` return `None` when no API-key header is present, instead of raising `AuthenticationFailed`?
2. Why does `authenticate()` query by `prefix` first and then loop with `constant_time_compare`, instead of querying `APIKey.objects.filter(key_hash=provided_hash)` directly?
3. What does `from None` accomplish on line 70 of `apps/api_keys/authentication.py`?

---

**Previous:** [5.2 · Subscription services, middleware, and API](02-subscription-services-middleware-and-api.md) · **Next:** [5.4 · API key lifecycle and endpoints](04-api-key-lifecycle-and-endpoints.md)

<details><summary>Quiz answers</summary>

1. Returning `None` tells DRF "no API key was supplied — try the next auth class (e.g., `JWTAuthentication`) or treat as anonymous." Raising `AuthenticationFailed` would immediately abort every JWT and public request with 401.
2. Looking up by indexed `prefix` narrows candidates to usually one row, and comparing the SHA-256 hash in Python with `hmac.compare_digest` guarantees constant-time comparison (resisting timing side-channels).
3. It suppresses the chained `UnicodeDecodeError`, which would otherwise include the raw bytes from the client's header in logs/tracebacks.

</details>
