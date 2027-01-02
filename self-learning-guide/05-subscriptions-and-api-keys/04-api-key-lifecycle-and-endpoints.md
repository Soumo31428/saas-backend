# 5.4 · API Key Lifecycle and Endpoints

**Time:** 30 minutes · **Before this:** [5.3 · API key model and DRF auth class](03-api-keys-model-and-drf-auth.md) · **Part:** [Part 5](README.md)

**You will learn:**
- All four `/api/v1/api-keys/` operations (`list`, `create`, `revoke`, `rotate`).
- How `rotate_api_key()` stays safe on the Free plan (`max_api_keys=1`) using `select_for_update()` inside `@transaction.atomic`.
- One docstring-vs-code mismatch in `apps/api_keys/views.py`.

## Read

### Endpoints (`apps/api_keys/urls.py`)

| Method | Full URL | View | Action |
|---|---|---|---|
| `GET` | `/api/v1/api-keys/` | `APIKeyListCreateView.get` | Lists all your keys (safe `APIKeySerializer` — **no plaintext!**) |
| `POST` | `/api/v1/api-keys/` | `APIKeyListCreateView.post` | Checks `plan.max_api_keys`, returns `201` with `{"key": "sk_live_...", "api_key": {...}}` (shown **once**!) |
| `POST` | `/api/v1/api-keys/<uuid:key_id>/revoke/` | `APIKeyRevokeView.post` | Sets `revoked_at` (raises `409 already_revoked` if already revoked) |
| `POST` | `/api/v1/api-keys/<uuid:key_id>/rotate/` | `APIKeyRotateView.post` | Locks old row, revokes it, creates replacement with same `name`, returns new plaintext once |

### Docstring vs code alert in `apps/api_keys/views.py`!

Line 1 of `apps/api_keys/views.py` reads:
> `"""API key endpoints (JWT-authenticated; not API-key authenticated)."""`

However, **none** of the three views override `authentication_classes`! So they inherit `REST_FRAMEWORK["DEFAULT_AUTHENTICATION_CLASSES"]`, which includes **both** `JWTAuthentication` and `APIKeyAuthentication`. Right now, a stolen API key *can* actually list, revoke, or rotate keys on `/api/v1/api-keys/`. Restricting `authentication_classes = [JWTAuthentication]` would align the code with the docstring.

## Do

1. Open `apps/api_keys/serializers.py`, `apps/api_keys/services.py`, `apps/api_keys/urls.py`, and `apps/api_keys/views.py`.
2. Trace what happens on a **Free** plan (`max_api_keys = 1`) during `POST /api/v1/api-keys/<id>/rotate/`:
   - Line 58 locks the old `APIKey` row (`select_for_update()`).
   - Line 64 calls `old.revoke()` (`revoked_at` becomes non-null!).
   - Line 65 calls `create_api_key()`, which counts `revoked_at__isnull=True` -> count is now **0 < 1**, so creation succeeds!
   - If `create_api_key()` threw an error, `@transaction.atomic` would roll back `old.revoke()` too!

## Check

Confirm from the files you opened:
- `APIKeySerializer` exposes `id`, `name`, `prefix`, `is_active`, `last_used_at`, `revoked_at`, `created_at` — **never** `key_hash` or plaintext `key`.
- `APIKeyIssuedSerializer` wraps both `key` (plaintext) and `api_key` (`APIKeySerializer`).
- `revoke_api_key` and `rotate_api_key` both filter by `user=user`, returning `404` if another user tries to revoke/rotate your key ID.

## Line by line

### Piece 1 — `apps/api_keys/services.py`

<!-- source: apps/api_keys/services.py:14-65 -->
```python
@dataclass
class IssuedKey:
    """Plaintext key + persisted record. Plaintext is returned once only."""

    plaintext: str
    api_key: APIKey


@transaction.atomic
def create_api_key(*, user, name: str) -> IssuedKey:
    """Issue a new API key for the user, subject to plan limits."""
    sub = get_active_subscription(user)
    plan_max = sub.plan.max_api_keys if sub else 1
    current_active = APIKey.objects.filter(user=user, revoked_at__isnull=True).count()
    if current_active >= plan_max:
        raise PermissionDenied(
            f"Your plan allows at most {plan_max} active API key(s).",
            code="api_key_limit_reached",
            details={"limit": plan_max, "current": current_active},
        )

    plaintext = generate_plaintext_key()
    key = APIKey.objects.create(
        user=user,
        name=name.strip()[:120] or "default",
        prefix=split_prefix(plaintext),
        key_hash=compute_hash(plaintext),
    )
    return IssuedKey(plaintext=plaintext, api_key=key)


def revoke_api_key(*, user, key_id) -> APIKey:
    key = APIKey.objects.filter(id=key_id, user=user).first()
    if not key:
        raise NotFound("API key not found.", code="api_key_not_found")
    if not key.is_active:
        raise Conflict("API key already revoked.", code="already_revoked")
    key.revoke()
    return key


@transaction.atomic
def rotate_api_key(*, user, key_id) -> IssuedKey:
    """Revoke the existing key and issue a new one with the same name."""
    old = APIKey.objects.select_for_update().filter(id=key_id, user=user).first()
    if not old:
        raise NotFound("API key not found.", code="api_key_not_found")
    if not old.is_active:
        raise Conflict("Cannot rotate a revoked key.", code="already_revoked")
    name = old.name
    old.revoke()
    return create_api_key(user=user, name=name)
```

- **Lines 14–19:** Using a Python `@dataclass` avoids returning an unclear tuple `(plaintext, key)` where callers might forget the element order!
- **Lines 25–33:** Queries `get_active_subscription(user)` straight from the DB (not stale JWT claims or middleware!) and falls back to `1` if somehow unsubscribed. Notice there is a subtle concurrency edge case: two simultaneous `POST /api-keys/` requests could both read `current_active = 0` and both pass `>= 1` (locking the `User` row with `select_for_update()` would close that).
- **Line 38:** `name.strip()[:120] or "default"` safely trims whitespace, respects `max_length=120`, and supplies `"default"` if only spaces were sent.
- **Line 58:** `select_for_update()` tells PostgreSQL to lock the `old` row until the transaction finishes, preventing two simultaneous rotate calls on the same key from issuing two replacements!

### Piece 2 — `apps/api_keys/views.py`

<!-- source: apps/api_keys/views.py:22-54 -->
```python
class APIKeyListCreateView(APIView):
    """List your API keys (hashed; no plaintext). Create a new one."""

    permission_classes = [IsAuthenticated]

    @extend_schema(
        responses=APIKeySerializer(many=True),
        tags=["API Keys"],
        summary="List my API keys",
    )
    def get(self, request: Request) -> Response:
        keys = APIKey.objects.filter(user=request.user).order_by("-created_at")
        return success(APIKeySerializer(keys, many=True).data)

    @extend_schema(
        request=APIKeyCreateSerializer,
        responses={201: APIKeyIssuedSerializer},
        tags=["API Keys"],
        summary="Create a new API key (plaintext shown once)",
    )
    def post(self, request: Request) -> Response:
        serializer = APIKeyCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        issued = services.create_api_key(
            user=request.user, name=serializer.validated_data["name"]
        )
        return success(
            APIKeyIssuedSerializer(
                {"key": issued.plaintext, "api_key": issued.api_key}
            ).data,
            "API key created. Save it now — it will not be shown again.",
            status=status.HTTP_201_CREATED,
        )
```

- **Line 25:** Notice `authentication_classes` is not restricted to `[JWTAuthentication]`, despite line 1's docstring!
- **Lines 49–54:** Returns HTTP `201 Created` with the plaintext key exactly once—if the user loses it, they must revoke/rotate and create a new one.

### Piece 3 — `apps/api_keys/serializers.py`

<!-- source: apps/api_keys/serializers.py:9-36 -->
```python
class APIKeySerializer(serializers.ModelSerializer):
    """Safe representation — never includes the plaintext key."""

    is_active = serializers.BooleanField(read_only=True)

    class Meta:
        model = APIKey
        fields = (
            "id",
            "name",
            "prefix",
            "is_active",
            "last_used_at",
            "revoked_at",
            "created_at",
        )
        read_only_fields = fields


class APIKeyCreateSerializer(serializers.Serializer):
    name = serializers.CharField(max_length=120)


class APIKeyIssuedSerializer(serializers.Serializer):
    """Response payload when a new key is generated. `key` is shown once."""

    key = serializers.CharField()
    api_key = APIKeySerializer()
```

- **Lines 9–36:** Again notice how clean this split is: `APIKeySerializer` hides `key_hash` and has no plaintext field; `APIKeyIssuedSerializer` is used *only* on `POST /api-keys/` and `POST /api-keys/{id}/rotate/` to return the plaintext `key` once!

## If it didn't work

| You see | It means | Fix |
|---|---|---|
| `403 api_key_limit_reached` creating a 2nd key | User is on Free (`max_api_keys = 1`). | Revoke an old key, rotate the existing one, or upgrade to `pro` (`10`) / `enterprise` (`100`). |
| `409 already_revoked` rotating a key | You already revoked that key. | Create a fresh key via `POST /api/v1/api-keys/` instead. |
| Lost plaintext key after closing response | Database stores only `key_hash` (SHA-256). | It cannot be recovered; revoke the old key and issue a new one. |

## Quiz

1. Why must `rotate_api_key()` call `old.revoke()` *before* calling `create_api_key()`, and why is `@transaction.atomic` critical there?
2. What does `select_for_update()` protect against in `rotate_api_key()`?
3. What mismatch exists between the module docstring at line 1 of `apps/api_keys/views.py` and the view classes below it?

---

**Previous:** [5.3 · API key model and DRF auth class](03-api-keys-model-and-drf-auth.md) · **Next:** [Part 6 · Analytics and Dashboard](../06-analytics-and-dashboard/README.md)

<details><summary>Quiz answers</summary>

1. Calling `old.revoke()` first drops the active key count by 1 so rotation succeeds even for a Free user at `max_api_keys = 1`. Wrapping both in `@transaction.atomic` guarantees that if `create_api_key()` fails, the revocation is rolled back and the user doesn't lose their only working key.
2. It locks the `old` row in PostgreSQL until the transaction ends, blocking two simultaneous rotate requests from both passing `if not old.is_active` and minting two replacement keys.
3. Line 1 says `(JWT-authenticated; not API-key authenticated)`, but none of the three views set `authentication_classes = [JWTAuthentication]`, so `APIKeyAuthentication` is still accepted on all `/api/v1/api-keys/` endpoints.

</details>
