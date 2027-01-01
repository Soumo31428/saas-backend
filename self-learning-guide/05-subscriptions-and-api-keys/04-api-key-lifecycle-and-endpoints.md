# 5.4 · API Key Lifecycle and Endpoints

**Time:** 30 min · **Before this:** [5.3 · API Keys Model and DRF Authentication](03-api-keys-model-and-drf-auth.md) · **Part:** [Part 5](README.md)

**You will learn:**
- How `create_api_key` enforces per-plan key limits (`1` / `10` / `100`)
- How `rotate_api_key` uses `select_for_update()` to lock the row during revocation + reissue
- One docstring-vs-code mismatch in `apps/api_keys/views.py`

## Read

`apps/api_keys/services.py` keeps the plaintext key alive for exactly one return value—wrapped in a Python **`@dataclass`** called `IssuedKey`—so `APIKeyListCreateView` and `APIKeyRotateView` can hand it to the caller *once*, while `GET /api/v1/api-keys/` uses `APIKeySerializer`, which has **no** `key` field at all!

| Method & full path | View | Service call | HTTP status |
| --- | --- | --- | --- |
| `GET /api/v1/api-keys/` | `APIKeyListCreateView.get` | queryset filtered by `user` | `200` |
| `POST /api/v1/api-keys/` | `APIKeyListCreateView.post` | `create_api_key` | `201` (or `403` `api_key_limit_reached`) |
| `POST /api/v1/api-keys/<uuid:key_id>/revoke/` | `APIKeyRevokeView.post` | `revoke_api_key` | `200` (or `404`/`409`) |
| `POST /api/v1/api-keys/<uuid:key_id>/rotate/` | `APIKeyRotateView.post` | `rotate_api_key` | `200` (or `404`/`409`) |

Notice **rotation ordering**: `rotate_api_key` revokes the old key **first** and then calls `create_api_key(...)`. Why does order matter? Because a Free user has `max_api_keys = 1`! If it issued the new key first, `current_active` would briefly be `1 >= 1`, failing with `403 api_key_limit_reached`! And because both steps sit inside `@transaction.atomic`, a crash rolls back the revocation too.

> **Docstring-vs-code mismatch (`apps/api_keys/views.py:1`):** The top docstring says `"""API key endpoints (JWT-authenticated; not API-key authenticated)."""`, yet none of the three views override `authentication_classes`. They inherit `REST_FRAMEWORK["DEFAULT_AUTHENTICATION_CLASSES"]`, which **includes `APIKeyAuthentication`**—meaning an existing API key *can* currently create, list, revoke, or rotate API keys!

## Do

1. Read `apps/api_keys/services.py`, `apps/api_keys/serializers.py`, and `apps/api_keys/views.py` below.
2. Open `apps/api_keys/urls.py` to confirm the exact URL parameter converter (`<uuid:key_id>`).
3. Trace what happens if a Free user with 1 active key sends two simultaneous `rotate` requests for the same `key_id`.

## Check

- `select_for_update()` (line 58) locks the `old` row in PostgreSQL until the first transaction finishes.
- Request 1 revokes the old key, issues a new one, and commits.
- Request 2 wakes up, checks `if not old.is_active:` (now `False`!), and raises `Conflict("Cannot rotate a revoked key.", code="already_revoked")` → HTTP `409`, instead of issuing **two** replacement keys!

## Line by line

### Piece 1: `apps/api_keys/services.py`

<!-- source: apps/api_keys/services.py:1-65 -->
```python
"""API key business logic."""
from __future__ import annotations

from dataclasses import dataclass

from django.db import transaction

from apps.common.exceptions import Conflict, NotFound, PermissionDenied
from apps.subscriptions.selectors import get_active_subscription

from .models import APIKey, compute_hash, generate_plaintext_key, split_prefix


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

- **Line 26** · Falls back to `1` active key if a user somehow has no active subscription.
- **Line 38** · `name.strip()[:120] or "default"` handles whitespace-only names cleanly without crashing on `max_length=120`.
- **Line 58** · `select_for_update()` prevents double-rotation races. *(Calm detail: `create_api_key` itself checks `count()` without locking the `User` row, so two simultaneous `POST /api-keys/` calls on a Free account could still race past `current_active >= plan_max`.)*

### Piece 2: `apps/api_keys/views.py`

<!-- source: apps/api_keys/views.py:1-54 -->
```python
"""API key endpoints (JWT-authenticated; not API-key authenticated)."""
from __future__ import annotations

from drf_spectacular.utils import extend_schema
from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.common.responses import success

from . import services
from .models import APIKey
from .serializers import (
    APIKeyCreateSerializer,
    APIKeyIssuedSerializer,
    APIKeySerializer,
)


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

- **Line 1 vs line 25** · Notice `authentication_classes` is not overridden here, so API keys work on `/api/v1/api-keys/` even though line 1 says they do not.
- **Lines 48–54** · Returns `{"key": "sk_live_...", "api_key": {...metadata...}}` with HTTP `201`.

## If it didn't work

| You see | It means | Fix |
| --- | --- | --- |
| `403` `api_key_limit_reached` | Active keys count hit `plan.max_api_keys` (1 for Free, 10 for Pro, 100 for Enterprise). | Revoke or rotate an existing key, or upgrade the plan. |
| Trying to retrieve a lost API key via `GET /api/v1/api-keys/` | Impossible by design—only `prefix` and `key_hash` are saved. | Call `POST /api/v1/api-keys/<id>/rotate/` to revoke the lost key and get a new one. |

## Quiz

1. Why must `rotate_api_key` call `old.revoke()` *before* calling `create_api_key(...)`?
2. What concurrency bug does `select_for_update()` on `apps/api_keys/services.py:58` prevent?
3. Does `apps/api_keys/views.py` currently enforce its own line-1 docstring claim ("not API-key authenticated")? Why or why not?

---

**Previous:** [5.3 · API Keys Model and DRF Authentication](03-api-keys-model-and-drf-auth.md) · **Next:** [Part 6 · Analytics and Dashboard](../06-analytics-and-dashboard/README.md)

<details><summary>Quiz answers</summary>

1. Free accounts allow only 1 active key (`max_api_keys = 1`). Issuing the new key before revoking the old one would fail with `403 api_key_limit_reached`.
2. It locks the `APIKey` row during the transaction so two simultaneous rotate requests cannot both see `is_active == True` and issue two replacement keys.
3. No. None of the views override `authentication_classes`, so they inherit `REST_FRAMEWORK["DEFAULT_AUTHENTICATION_CLASSES"]`, which includes `APIKeyAuthentication`.

</details>
