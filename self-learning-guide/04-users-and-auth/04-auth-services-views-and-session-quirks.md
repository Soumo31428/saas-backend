# 4.4 · Auth Services, Views, and Session Quirks

**Time:** 40 minutes · **Before this:** [4.3 · Auth models and JWT claims](03-auth-models-and-jwt-claims.md) · **Part:** [Part 4](README.md)

**You will learn:**
- Every one of the 10 `/api/v1/auth/` endpoints and how serializers, services, and views wire them together.
- How user-enumeration protection works on resend-verification and password-reset.
- Two subtle real-world bugs/quirks: `RefreshView` vs `UserSession.refresh_jti`, and `SessionRevokeView` vs SimpleJWT's blacklist.

## Read

Here is the complete authentication API surface (`apps/authentication/urls.py`):

| Method | Full URL | View | Auth required? | Core action |
|---|---|---|---|---|
| `POST` | `/api/v1/auth/register/` | `RegisterView` | No (`AllowAny`, no auth classes) | Creates user + Free plan + hashed token + Celery email |
| `POST` | `/api/v1/auth/login/` | `LoginView` | No (`AllowAny`, keeps default auth list) | Validates credentials + verified flag, creates `UserSession`, marks `last_login_at`, returns JWT pair + `user` |
| `POST` | `/api/v1/auth/token/refresh/` | `RefreshView` | No | SimpleJWT `TokenRefreshView`: rotates refresh & blacklists old |
| `POST` | `/api/v1/auth/logout/` | `LogoutView` | Yes | Blacklists submitted refresh token + revokes matching `UserSession` |
| `POST` | `/api/v1/auth/verify-email/` | `VerifyEmailView` | No | Consumes hashed token, sets `is_verified = True` |
| `POST` | `/api/v1/auth/resend-verification/` | `ResendVerificationView` | No | Silently queues fresh token if user exists & unverified |
| `POST` | `/api/v1/auth/password/reset/` | `PasswordResetRequestView` | No | Silently queues 1-hour reset token if user exists & active |
| `POST` | `/api/v1/auth/password/reset/confirm/` | `PasswordResetConfirmView` | No | Resets password, consumes token, invalidates all other unused reset tokens |
| `GET` | `/api/v1/auth/sessions/` | `SessionListView` | Yes | Lists all user `UserSession` rows (active and revoked!) |
| `POST` | `/api/v1/auth/sessions/<uuid:session_id>/revoke/` | `SessionRevokeView` | Yes | Marks that `UserSession.revoked_at` |

### Why do `resend-verification` and `password/reset` always return 200?

If `/auth/password/reset/` returned `404` for unknown emails, attackers could feed a million emails into it to discover who has an account (**user enumeration**). Returning the exact same `200` message regardless hides whether the email exists.

### Real-world quirks to notice in `apps/authentication/`

1. **Refresh rotation vs `UserSession.refresh_jti`:** `SIMPLE_JWT["ROTATE_REFRESH_TOKENS"] = True` and `BLACKLIST_AFTER_ROTATION = True` (`base.py:228-229`). When a user refreshes their token via `RefreshView` (which just subclasses SimpleJWT's `TokenRefreshView` without overriding logic), SimpleJWT issues a **brand-new refresh token with a new `jti`** and blacklists the old one — **without updating `UserSession.refresh_jti`**. Later, when the user calls `POST /auth/logout/` with their *latest* refresh token, `logout()` searches `UserSession.objects.filter(refresh_jti=jti, ...)` and finds **no match**, so the session row stays marked `is_active: True` forever (even though the refresh token itself IS blacklisted)!
2. **`revoke_session()` doesn't blacklist the JWT:** `POST /auth/sessions/{id}/revoke/` sets `session.revoked_at = now()`, yet it does **not** add the corresponding `refresh_jti` to SimpleJWT's `token_blacklist` table! So a revoked device could still refresh its token unless `OutstandingToken`/`BlacklistedToken` is also updated.
3. **`SessionListView` returns *all* sessions, not just active ones:** The OpenAPI summary says `"List my active sessions"`, while line 199 queries `UserSession.objects.filter(user=request.user)` with no `revoked_at__isnull=True` filter—so clients must check each item's `is_active` boolean!
4. **Celery inside `@transaction.atomic`:** `register_user()` calls `issue_verification_token()` which calls `send_verification_email.delay(...)` *inside* the atomic block. On a fast worker, Celery can pick up the task before PostgreSQL finishes committing the new `User` row—causing `send_verification_email` to log `"user ... not found"`! (Django's `transaction.on_commit(...)` solves this in production systems.)

## Do

1. Open `apps/authentication/serializers.py`, `apps/authentication/services.py`, `apps/authentication/urls.py`, and `apps/authentication/views.py`.
2. Trace `register_user()` -> `create_user_service()` -> `enroll_in_free_plan()` -> `issue_verification_token()` -> `send_verification_email.delay()`.
3. Notice `LoginView` does **not** set `authentication_classes: list = []` (unlike `RegisterView`), and read lines 69–70 explaining why! *(Also notice `RefreshView` returns SimpleJWT's raw `{"access": ..., "refresh": ...}` directly, without the `success()` wrapper!)*

## Check

Verify in the files you opened:
- `RegistrationSerializer.validate_email()`, `ResendVerificationSerializer`, and `PasswordResetRequestSerializer` all strip and lowercase email.
- `confirm_password_reset()` marks **all other** unused `PasswordResetToken` rows for that user as used (lines 134–136).
- `LogoutView` requires `IsAuthenticated` and returns `success(message="Logged out.")`.

## Line by line

### Piece 0 — `apps/authentication/serializers.py`

<!-- source: apps/authentication/serializers.py:1-65 -->
```python
"""Authentication request/response serializers."""
from __future__ import annotations

from rest_framework import serializers

from apps.common.validators import validate_strong_password

# Re-export the custom JWT serializer so settings.SIMPLE_JWT can find it
from .tokens import CustomTokenObtainPairSerializer  # noqa: F401


class RegistrationSerializer(serializers.Serializer):
    """Validates new user signup."""

    email = serializers.EmailField()
    password = serializers.CharField(write_only=True, min_length=10)
    first_name = serializers.CharField(required=False, allow_blank=True, max_length=120)
    last_name = serializers.CharField(required=False, allow_blank=True, max_length=120)

    def validate_password(self, value: str) -> str:
        validate_strong_password(value)
        return value

    def validate_email(self, value: str) -> str:
        return value.strip().lower()


class EmailVerificationSerializer(serializers.Serializer):
    token = serializers.CharField()


class ResendVerificationSerializer(serializers.Serializer):
    email = serializers.EmailField()

    def validate_email(self, value: str) -> str:
        return value.strip().lower()


class PasswordResetRequestSerializer(serializers.Serializer):
    email = serializers.EmailField()

    def validate_email(self, value: str) -> str:
        return value.strip().lower()


class PasswordResetConfirmSerializer(serializers.Serializer):
    token = serializers.CharField()
    new_password = serializers.CharField(write_only=True, min_length=10)

    def validate_new_password(self, value: str) -> str:
        validate_strong_password(value)
        return value


class LogoutSerializer(serializers.Serializer):
    refresh = serializers.CharField()


class SessionSerializer(serializers.Serializer):
    id = serializers.UUIDField(read_only=True)
    user_agent = serializers.CharField(read_only=True)
    ip_address = serializers.IPAddressField(read_only=True, allow_null=True)
    created_at = serializers.DateTimeField(read_only=True)
    last_seen_at = serializers.DateTimeField(read_only=True)
    is_active = serializers.BooleanField(read_only=True)
```

- **Line 9:** Re-exports `CustomTokenObtainPairSerializer` so `config/settings/base.py:236` finds it at `apps.authentication.serializers.CustomTokenObtainPairSerializer`.
- **Lines 12–56:** Every input serializer is a plain `serializers.Serializer` (no `.save()`). Notice `EmailVerificationSerializer` and `LogoutSerializer` each hold just one required string field — keeping views clean and OpenAPI docs accurate.

### Piece 1 — `apps/authentication/services.py` (registration & verification)

<!-- source: apps/authentication/services.py:34-96 -->
```python
@transaction.atomic
def register_user(
    *,
    email: str,
    password: str,
    first_name: str = "",
    last_name: str = "",
) -> User:
    """Create a user and dispatch the verification email."""
    user = create_user_service(
        email=email,
        password=password,
        first_name=first_name,
        last_name=last_name,
    )
    issue_verification_token(user)
    return user


def issue_verification_token(user: User) -> str:
    """Generate a new email verification token, store its hash, send email.

    Returns the plaintext token (for testing); never log it.
    """
    plaintext = generate_secure_token()
    EmailVerificationToken.objects.create(
        user=user,
        token_hash=hash_token(plaintext),
        expires_at=EmailVerificationToken.default_expiry(),
    )
    # Hand off to Celery so the API call isn't blocked on SMTP latency
    send_verification_email.delay(user_id=str(user.id), token=plaintext)
    return plaintext


def verify_email(token: str) -> User:
    """Consume a verification token and mark the user as verified."""
    token_obj = (
        EmailVerificationToken.objects.select_related("user")
        .filter(token_hash=hash_token(token))
        .first()
    )
    if not token_obj or not token_obj.is_valid():
        raise ValidationError("Invalid or expired verification token.", code="invalid_token")

    user = token_obj.user
    with transaction.atomic():
        token_obj.consume()
        if not user.is_verified:
            user.is_verified = True
            user.save(update_fields=["is_verified", "updated_at"])
    return user


def resend_verification(email: str) -> None:
    """Issue a fresh verification token for an unverified account.

    For security, this returns silently whether or not the email exists.
    """
    user = get_user_by_email(email)
    if not user or user.is_verified:
        return
    issue_verification_token(user)
```

- **Line 65:** Passes `str(user.id)` (not the `UUID` object) because `CELERY_TASK_SERIALIZER = "json"` cannot serialize raw Python `UUID` objects!
- **Line 72:** `select_related("user")` avoids an extra query when line 79 reads `token_obj.user`.
- **Lines 76–77:** Notice both "token not found", "already used", and "expired" return the exact same error (`invalid_token`) so attackers learn nothing about token state.

### Piece 2 — `apps/authentication/services.py` (password reset & sessions)

<!-- source: apps/authentication/services.py:102-176 -->
```python
def request_password_reset(email: str) -> None:
    """Issue a password-reset token. Always returns silently to avoid leaking
    which emails are registered."""
    user = get_user_by_email(email)
    if not user or not user.is_active:
        return
    plaintext = generate_secure_token()
    PasswordResetToken.objects.create(
        user=user,
        token_hash=hash_token(plaintext),
        expires_at=PasswordResetToken.default_expiry(),
    )
    send_password_reset_email.delay(user_id=str(user.id), token=plaintext)


@transaction.atomic
def confirm_password_reset(*, token: str, new_password: str) -> User:
    """Consume a reset token and update the password."""
    token_obj = (
        PasswordResetToken.objects.select_related("user")
        .filter(token_hash=hash_token(token))
        .first()
    )
    if not token_obj or not token_obj.is_valid():
        raise ValidationError("Invalid or expired reset token.", code="invalid_token")

    user = token_obj.user
    user.set_password(new_password)
    user.save(update_fields=["password", "updated_at"])
    token_obj.consume()

    # Invalidate any other outstanding reset tokens for this user
    PasswordResetToken.objects.filter(user=user, used_at__isnull=True).exclude(
        id=token_obj.id
    ).update(used_at=token_obj.used_at)
    return user


# ---------------------------------------------------------------------------
# Session tracking
# ---------------------------------------------------------------------------
def record_session(
    *, user: User, refresh_token: RefreshToken, user_agent: str, ip_address: str | None
) -> UserSession:
    """Create a session row for an issued refresh token."""
    return UserSession.objects.create(
        user=user,
        refresh_jti=refresh_token["jti"],
        user_agent=user_agent[:512],
        ip_address=ip_address or None,
    )


def logout(refresh_token_str: str) -> None:
    """Blacklist a refresh token and revoke its session record."""
    try:
        token = RefreshToken(refresh_token_str)
    except TokenError as exc:
        raise AuthenticationFailed("Invalid refresh token.", code="invalid_refresh_token") from exc

    jti = token.get("jti")
    token.blacklist()
    session = UserSession.objects.filter(refresh_jti=jti, revoked_at__isnull=True).first()
    if session:
        session.revoke()


def revoke_session(*, user: User, session_id: Any) -> None:
    """Revoke a specific session belonging to the user."""
    session = UserSession.objects.filter(id=session_id, user=user).first()
    if not session:
        raise NotFound("Session not found.", code="session_not_found")
    if session.revoked_at:
        raise Conflict("Session already revoked.", code="already_revoked")
    session.revoke()
```

- **Lines 134–136:** Smart security hygiene! If the user clicked "Forgot password" twice and uses the second email, the first email's reset link dies immediately too.
- **Line 150:** Truncates `user_agent[:512]` to match `max_length=512` on the column so an unusually long browser header never crashes Postgres.
- **Lines 156–166:** Notice `logout()` accepts *any* valid refresh token without checking `token["user_id"] == request.user.id` (an enhancement worth noting if two accounts share a client bug!).
- **Lines 169–176:** Filters by `user=user` so one user cannot revoke another user's session even if they guess its UUID (returns `404` instead of `403`, hiding whether the session exists!).

### Piece 3 — `apps/authentication/views.py` (Login, Refresh, Sessions)

<!-- source: apps/authentication/views.py:65-103 -->
```python
class LoginView(APIView):
    """Custom token-obtain view that records a session row."""

    permission_classes = [AllowAny]
    # Keep JWTAuthentication in the list so DRF can produce a proper 401
    # (WWW-Authenticate header) when AuthenticationFailed is raised.

    @extend_schema(
        request=CustomTokenObtainPairSerializer,
        responses={
            200: OpenApiResponse(description="JWT tokens issued."),
        },
        tags=["Authentication"],
        summary="Login (obtain JWT pair)",
    )
    def post(self, request: Request) -> Response:
        serializer = CustomTokenObtainPairSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data

        user = serializer.user
        refresh = RefreshToken(data["refresh"])
        services.record_session(
            user=user,
            refresh_token=refresh,
            user_agent=request.META.get("HTTP_USER_AGENT", ""),
            ip_address=client_ip(request),
        )
        user.mark_logged_in()
        return success(data, "Login successful.")


class RefreshView(TokenRefreshView):
    permission_classes = [AllowAny]
    authentication_classes: list = []

    @extend_schema(tags=["Authentication"], summary="Refresh JWT access token")
    def post(self, request, *args, **kwargs):  # type: ignore[override]
        return super().post(request, *args, **kwargs)
```

- **Lines 69–70:** In DRF, if `authentication_classes` is empty, raising `AuthenticationFailed` gets downgraded to `403 Forbidden` because DRF has no auth header scheme for `WWW-Authenticate`! Keeping `JWTAuthentication` ensures wrong passwords and unverified logins return **`401 Unauthorized`**.
- **Line 86:** Re-parses `data["refresh"]` into a `RefreshToken` object strictly to extract its `jti` claim for `record_session()`.

<!-- source: apps/authentication/views.py:190-204 -->
```python
class SessionListView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(
        responses=SessionSerializer(many=True),
        tags=["Authentication"],
        summary="List my active sessions",
    )
    def get(self, request: Request) -> Response:
        qs = UserSession.objects.filter(user=request.user).order_by("-created_at")
        data = SessionSerializer(qs, many=True).data
        # `is_active` is derived; emit it explicitly
        for row, session in zip(data, qs, strict=False):
            row["is_active"] = session.is_active
        return success(data)
```

- **Lines 199–203:** Actually `SessionSerializer` already declares `is_active = serializers.BooleanField(read_only=True)`, and lines 202–203 explicitly reassign it from `session.is_active`. Note again that the queryset includes both active and revoked rows.

## If it didn't work

| You see | It means | Fix |
|---|---|---|
| `POST /auth/login/` returns `401 email_not_verified` | Account was created, not verified yet. | Verify via `POST /auth/verify-email/` using the link caught in MailHog (`http://localhost:8025/`). |
| After calling `/auth/token/refresh/`, `POST /auth/logout/` leaves the session showing `is_active: true` | `RefreshView` rotated the refresh token to a new `jti` without updating `UserSession.refresh_jti`. | Known quirk in this codebase! The new refresh token *is* blacklisted; only the `UserSession` row wasn't updated. |
| Celery logs `send_verification_email: user <id> not found` on signup | Celery picked up `.delay()` before the outer `@transaction.atomic` committed. | Rare race condition; using `transaction.on_commit(...)` prevents it. |

## Quiz

1. Why does `issue_verification_token()` pass `str(user.id)` instead of `user.id` to `send_verification_email.delay()`?
2. Why does `LoginView` deliberately leave `authentication_classes` unset (inheriting defaults) instead of setting `[]` like `RegisterView`?
3. Trace what happens if a user logs in, calls `/auth/token/refresh/` once, and then calls `/auth/logout/` with the **new** refresh token.

---

**Previous:** [4.3 · Auth models and JWT claims](03-auth-models-and-jwt-claims.md) · **Next:** [Part 5 · Subscriptions and API Keys](../05-subscriptions-and-api-keys/README.md)

<details><summary>Quiz answers</summary>

1. Celery uses JSON serialization (`CELERY_TASK_SERIALIZER = "json"`). A raw Python `UUID` object is not JSON-serializable, whereas `str(user.id)` is.
2. In DRF, when `authentication_classes` is empty, `AuthenticationFailed` is converted into `403 Forbidden` because there is no auth backend to supply a `WWW-Authenticate` header. Keeping `JWTAuthentication` ensures `401 Unauthorized` is returned.
3. The new refresh token IS blacklisted in `token_blacklist`, because `token.blacklist()` runs unconditionally. However, `UserSession` still stores the **original** `refresh_jti` from login (since `RefreshView` didn't update it), so `UserSession.objects.filter(refresh_jti=jti)` finds no match and leaves `revoked_at` as `None` (`is_active: True`).

</details>
