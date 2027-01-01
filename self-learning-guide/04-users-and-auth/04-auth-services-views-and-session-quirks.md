# 4.4 · Auth Services, Views, and Session Quirks

**Time:** 45 min · **Before this:** [4.3 · Auth Models and Custom JWT Claims](03-auth-models-and-jwt-claims.md) · **Part:** [Part 4](README.md)

**You will learn:**
- All 10 endpoints in `apps/authentication/urls.py` and which ones allow anonymous access
- Why `resend_verification` and `request_password_reset` stay silent for unknown emails (anti-enumeration)
- Five real subtleties/bugs in the current auth & session code to learn from calmly

## Read

This is the largest app in the repository (217 lines in `views.py`, 176 lines in `services.py`). Grouping its 10 endpoints by lifecycle makes it simple to digest:

| Group | Method & path (under `/api/v1/auth/`) | Auth required? | Service function |
| --- | --- | --- | --- |
| Signup | `POST register/` | No (`authentication_classes = []`) | `register_user` |
| Email verify | `POST verify-email/` | No | `verify_email` |
| Email resend | `POST resend-verification/` | No | `resend_verification` |
| Login | `POST login/` | No (keeps default auth classes!) | `record_session` + `mark_logged_in` |
| Refresh | `POST token/refresh/` | No | SimpleJWT `TokenRefreshView` |
| Logout | `POST logout/` | Yes | `logout` |
| Reset ask | `POST password/reset/` | No | `request_password_reset` |
| Reset done | `POST password/reset/confirm/` | No | `confirm_password_reset` |
| Sessions | `GET sessions/` | Yes | inline queryset in view |
| Revoke | `POST sessions/<uuid:session_id>/revoke/` | Yes | `revoke_session` |

### Anti-enumeration (why silent returns are good security)

If `POST /password/reset/` returned `404` for `"stranger@example.com"` and `200` for `"customer@example.com"`, an attacker could feed it a list of emails and discover every customer using your product! Both `resend_verification` and `request_password_reset` always return `200` with the same vague message (`"If the email is registered..."`).

### Five real subtleties in this app (calm learning points!)

1. **Transaction-vs-Celery race (`services.py:34-65`)**: `register_user` is `@transaction.atomic`, and inside it `issue_verification_token` calls `send_verification_email.delay(...)` immediately. If a fast Celery worker picks up the job *before* PostgreSQL commits, `User.objects.filter(id=user_id).first()` returns `None` and skips the email! Production code typically uses `transaction.on_commit(...)`.
2. **Old verification tokens stay valid (`services.py:53-66`)**: Calling `resend_verification` creates a new token without marking previous unused verification tokens as used (compare with `confirm_password_reset` lines 134–136, which *does* invalidate older unused reset tokens!).
3. **Refresh rotation doesn't update `UserSession` or use `success()` (`views.py:97-102`)**: `RefreshView` inherits SimpleJWT's `TokenRefreshView` unchanged, so (a) its response is raw `{"access": ..., "refresh": ...}` (no `success` envelope), and (b) when rotation issues a new refresh token, `UserSession.refresh_jti` still holds the *old* token's `jti`—so later `logout` with the new refresh token won't match and revoke the `UserSession` row!
4. **`SessionRevokeView` doesn't blacklist the refresh token (`services.py:168-176`)**: Revoking a session only sets `UserSession.revoked_at`, leaving the actual refresh token usable in SimpleJWT until it expires or is blacklisted.
5. **`SessionListView` returns all sessions & `logout` skips owner check**: `SessionListView`'s docstring says "List my active sessions", yet queries `UserSession.objects.filter(user=request.user)` (active *and* revoked, marked by `is_active`). And `logout(refresh_token_str)` blacklists any valid refresh token without checking whether its owner equals `request.user`.

## Do

1. Read the service excerpts and view excerpts below (`apps/authentication/services.py` and `apps/authentication/views.py`).
2. Open `apps/authentication/serializers.py` and check which serializers call `validate_strong_password`.
3. Trace what happens on paper if Alice logs in (`jti = "A"`), refreshes once (`jti = "B"`, `"A"` blacklisted), and then calls `POST /api/v1/auth/logout/` with refresh token `"B"`.

## Check

Your paper trace should show:
- `logout("B")` succeeds (`200 OK`) and **blacklists** refresh token `"B"`.
- Line 163 queries `UserSession.objects.filter(refresh_jti="B", revoked_at__isnull=True).first()`.
- Because the `UserSession` row still stores `refresh_jti="A"`, `session` is `None`—so `"B"` is blacklisted, yet Alice's `UserSession` row remains `is_active: true`!

## Line by line

### Piece 1: `apps/authentication/services.py` (registration & verification)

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

- **Line 65** · Enqueues the Celery email task inside `@transaction.atomic` (the subtle commit-race point explained above).
- **Lines 72–77** · Hashes the incoming plaintext token before querying PostgreSQL so the database never compares plaintext tokens.
- **Lines 80–84** · Wraps `consume()` and `is_verified = True` in one atomic block so a crash cannot mark the token used while leaving the user unverified.

### Piece 2: `apps/authentication/services.py` (password reset & sessions)

<!-- source: apps/authentication/services.py:117-176 -->
```python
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

- **Lines 134–136** · Great security hygiene: once one reset token succeeds, every other unused reset token for that user is immediately invalidated.
- **Line 151** · `user_agent[:512]` truncates long `User-Agent` headers safely to fit the `max_length=512` DB column instead of crashing with a database error.
- **Lines 156–165** · Blacklists the refresh token first, then revokes the matching `UserSession` row if found (does not check token owner vs `request.user`).
- **Lines 168–176** · Checks ownership (`user=user`) so Bob cannot revoke Alice's session, returns `404` if missing and `409` if already revoked, and marks `revoked_at` (without calling SimpleJWT's blacklist).

### Piece 3: `apps/authentication/views.py` (`LoginView`, `RefreshView`, `SessionListView`)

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

- **Lines 67–69** · Clever DRF detail! If `authentication_classes` were empty (`[]`), DRF would coerce `401 Unauthorized` into `403 Forbidden` because it has no auth scheme to place in the `WWW-Authenticate` response header! Keeping default auth classes preserves proper `401` status codes on wrong password / unverified email.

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

- **Line 199** · Queries *all* sessions for `request.user` (no `revoked_at__isnull=True` filter), despite the summary saying `"List my active sessions"`.

## If it didn't work

| You see | It means | Fix |
| --- | --- | --- |
| `403` instead of `401` on a custom unauthenticated endpoint raising `AuthenticationFailed` | `authentication_classes = []` removes the `WWW-Authenticate` header DRF needs for `401`. | Look at `LoginView` (`apps/authentication/views.py:68-69`) for why it keeps default auth classes. |
| Verification email task logs `user <id> not found` | Worker ran before `register_user`'s DB transaction committed. | Understand this classic Celery race—using `transaction.on_commit(...)` avoids it in real apps. |
| `RefreshView` response lacks `"success": true` | Inherits SimpleJWT's `TokenRefreshView.post` directly. | Read `data["access"]` and `data["refresh"]` at top level. |

## Quiz

1. Why does `request_password_reset` return `200 OK` even when the email is not registered?
2. Why does `LoginView` deliberately avoid setting `authentication_classes = []` while `RegisterView` does set it?
3. What are the two things that stay out of sync in `UserSession` when a user refreshes a token or calls `SessionRevokeView`?

---

**Previous:** [4.3 · Auth Models and Custom JWT Claims](03-auth-models-and-jwt-claims.md) · **Next:** [Part 5 · Subscriptions and API Keys](../05-subscriptions-and-api-keys/README.md)

<details><summary>Quiz answers</summary>

1. To prevent email enumeration attacks—returning the same message and status code stops attackers from probing which email addresses have accounts.
2. When `authentication_classes` is empty, DRF turns `AuthenticationFailed` exceptions into `403 Forbidden`. Keeping default auth classes lets DRF return a proper `401 Unauthorized` with a `WWW-Authenticate` header when credentials fail or the account is unverified.
3. On refresh (`RefreshView`), SimpleJWT rotates the refresh token to a new `jti`, but `UserSession.refresh_jti` still holds the old `jti`, so later `logout()` cannot match the row. On `SessionRevokeView`, `UserSession.revoked_at` is set, but SimpleJWT's token blacklist is not updated, so the refresh token remains usable until expiry.

</details>
