# 5.3 · API Keys Model and DRF Authentication

**Time:** 30 min · **Before this:** [5.2 · Subscription Services, Middleware, and API](02-subscription-services-middleware-and-api.md) · **Part:** [Part 5](README.md)

**You will learn:**
- Why `APIKey` stores a 12-character **`prefix`** alongside the 64-character **SHA-256 `key_hash`**
- How `APIKeyAuthentication` plugs into DRF and accepts two header formats
- Why `raise ... from None` prevents leaking raw invalid bytes in auth errors
- How `apps/api_keys/schema.py` teaches OpenAPI/Swagger about `X-API-Key`

## Read

When a customer's script wants to call your API automatically every night, short-lived 15-minute JWTs are inconvenient. **API keys** (`sk_live_<random>`) solve this:

1. **Key format**: `"sk_live_"` (8 chars) + `secrets.token_urlsafe(32)` (~43 random URL-safe chars) = ~51 chars total.
2. **Stored in DB**:
   - `prefix`: first 12 characters (e.g., `sk_live_a1b2`) — **indexed** for fast lookup and safe to show in the dashboard UI so users can tell keys apart!
   - `key_hash`: SHA-256 of the *full* key (`unique=True`).
   - Full plaintext key: **never stored**—shown once on creation.
3. **Authentication path** (inside `APIKeyAuthentication.authenticate`):
   - Accepts either `X-API-Key: sk_live_...` OR `Authorization: Api-Key sk_live_...`.
   - Returns `None` if neither header is present (letting DRF try other auth classes like `JWTAuthentication`!).
   - Looks up active rows matching `prefix`, loops through candidates (usually 1!), and checks hashes with `constant_time_compare`.
   - On success, returns `(candidate.user, candidate)`—setting `request.user` to the owner and `request.auth` to the `APIKey` row!

## Do

1. Read `apps/api_keys/models.py`, `apps/api_keys/authentication.py`, and `apps/api_keys/schema.py` below.
2. Open `apps/api_keys/apps.py` to see how `schema.py` gets imported automatically at startup inside `ready()`.
3. Trace what happens when a request carries:
   - Case A: `Authorization: Bearer <jwt>` (no `X-API-Key`)
   - Case B: `X-API-Key: sk_live_totallyfake`
   - Case C: a valid, non-revoked key belonging to a user with `is_active = False`

## Check

- Case A: `JWTAuthentication` runs first and succeeds before `APIKeyAuthentication` even runs; if JWT wasn't present, `_extract_key` returns `None` to fall through.
- Case B: `prefix` is `"sk_live_tota"`, no matching candidate passes `constant_time_compare`, raises `AuthenticationFailed("Invalid API key.")` → HTTP `401`.
- Case C: Hash matches, line 40 checks `candidate.user.is_active` → raises `AuthenticationFailed("User account is disabled.")` → HTTP `401`.

## Line by line

### Piece 1: `apps/api_keys/models.py`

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

- **Line 12** · `"sk_live_"` makes leaked keys instantly recognizable (including by secret scanners like `gitleaks`—see `.gitleaks.toml` in Lesson 7.3!).
- **Line 49** · `mark_used()` uses `.update(last_used_at=...)` rather than `self.save()` so it updates just one column cleanly without overwriting `revoked_at` if the key is revoked at the same moment.

### Piece 2: `apps/api_keys/authentication.py`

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

- **Line 25** · Django uppercases HTTP headers and prefixes them with `HTTP_`, replacing `-` with `_`, so `X-API-Key` becomes `request.META["HTTP_X_API_KEY"]`.
- **Lines 42–45** · Failure to update `last_used_at` is logged and swallowed so a transient write issue does not lock out a valid key.
- **Lines 52–53** · Implementing `authenticate_header` tells DRF to return `401` (with `WWW-Authenticate: Api-Key`) instead of `403`.
- **Lines 67–70** · Thoughtful security detail! `from None` hides the chained `UnicodeDecodeError` so raw secret bytes aren't echoed into logs or debug pages. *(Tiny edge case on line 64: `auth[0].decode("ascii")` sits outside the `try`, so non-ASCII bytes in the auth scheme keyword itself could raise `UnicodeDecodeError`.)*

### Piece 3: `apps/api_keys/schema.py`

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

- **Lines 7–12** · Connects our custom auth class to `SPECTACULAR_SETTINGS["SECURITY"]` in `config/settings/base.py`, putting an **Authorize** button for `X-API-Key` inside Swagger UI!

## If it didn't work

| You see | It means | Fix |
| --- | --- | --- |
| `401` `"Invalid API key."` after sending a revoked key | Query on line 36 filters `revoked_at__isnull=True`. | Create or rotate a new key; revoked keys can never be reactivated. |
| Swagger UI missing the `X-API-Key` option | `apps/api_keys/apps.py:ready()` wasn't importing `schema.py`. | Confirm `"apps.api_keys"` is in `LOCAL_APPS` (`config/settings/base.py:72`). |

## Quiz

1. Why does `APIKey` store a `prefix` column if `key_hash` already uniquely identifies the key?
2. What does `APIKeyAuthentication.authenticate()` return when *neither* `X-API-Key` nor `Authorization: Api-Key` is present, and why is that different from raising `AuthenticationFailed`?
3. Why does line 70 of `apps/api_keys/authentication.py` use `from None`?

---

**Previous:** [5.2 · Subscription Services, Middleware, and API](02-subscription-services-middleware-and-api.md) · **Next:** [5.4 · API Key Lifecycle and Endpoints](04-api-key-lifecycle-and-endpoints.md)

<details><summary>Quiz answers</summary>

1. Two reasons: human usability (showing `sk_live_a1b2...` in lists so users recognize which key is which without exposing the secret) and indexed narrowing before running constant-time hash comparison.
2. It returns `None`, signaling "this auth scheme does not apply—try the next auth class (or treat the caller as anonymous)". Raising `AuthenticationFailed` would immediately abort the request with `401`.
3. `UnicodeDecodeError` quotes the raw bytes sent in the header. Using `from None` prevents leaking accidental secret material into exception chains or logs.

</details>
