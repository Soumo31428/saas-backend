# 4.3 · Auth Models and JWT Claims

**Time:** 30 minutes · **Before this:** [4.2 · User selectors, services, and endpoints](02-user-selectors-services-and-endpoints.md) · **Part:** [Part 4](README.md)

**You will learn:**
- How `EmailVerificationToken`, `PasswordResetToken`, and `UserSession` store one-shot hashed tokens and device sessions.
- How `CustomTokenObtainPairSerializer` embeds `email`, `role`, `is_verified`, and `plan` into JWTs.
- Two subtle details inside `tokens.py` (`is_active` check timing and `expires_at` missing from the `plan` query).

## Read

Think of the three models in `apps/authentication/models.py` like **paper tickets and a sign-in clipboard**:
- `EmailVerificationToken` — a one-use ticket emailed on signup (valid **24 hours**, `EMAIL_VERIFICATION_TOKEN_TTL_HOURS`).
- `PasswordResetToken` — a one-use ticket emailed on forgot-password (valid **1 hour**, `PASSWORD_RESET_TOKEN_TTL_HOURS`).
- `UserSession` — a clipboard line created at login storing the refresh token's unique ID (`jti`), browser/app (`user_agent`), and IP address.

Both token models store **only** `token_hash` (64-character SHA-256 hex digest). Once used, `consume()` sets `used_at` rather than deleting the row—leaving an audit trail and ensuring the same link can never be used twice.

### Custom JWT claims

When `CustomTokenObtainPairSerializer.get_token(user)` builds a JWT, SimpleJWT copies custom claims onto the refresh token and automatically mirrors them into the access token payload:
- `user_id` (UUID string — added by SimpleJWT)
- `email`
- `role` (`"customer"`, `"staff"`, or `"admin"`)
- `is_verified` (`True` / `False`)
- `plan` (slug of the user's `active` subscription, defaulting to `"free"`)

## Do

1. Open `apps/authentication/models.py` and `apps/authentication/tokens.py`.
2. Also check `config/settings/base.py` lines 226–237 to confirm how `SIMPLE_JWT` points to `CustomTokenObtainPairSerializer` (via `apps/authentication/serializers.py` line 9 re-export!).
3. Check the two subtle details in `tokens.py`:
   - Line 32 queries `active_sub.filter(status="active").select_related("plan").first()` — does it check `expires_at`? No! If a paid plan expired 5 minutes ago and the nightly Celery sweep hasn't run yet, the JWT still claims the old `plan`.
   - Line 40 checks `if not self.user.is_active:` *after* `super().validate(attrs)` — Django's default `ModelBackend` already blocks inactive users inside `super().validate()`, returning a generic 401 before line 40 is reached!

## Check

Confirm from the files you opened:
- `_ActiveTokenManager.active()` exists on both token models (though services call `.filter(...)` + `.is_valid()` directly).
- `SIMPLE_JWT["TOKEN_OBTAIN_SERIALIZER"]` in `config/settings/base.py:236` points to `"apps.authentication.serializers.CustomTokenObtainPairSerializer"`, which `serializers.py:9` re-exports from `.tokens`.
- `UserSession.refresh_jti` has `unique=True, db_index=True`.

## Line by line

### Piece 1 — `apps/authentication/models.py`

<!-- source: apps/authentication/models.py:17-54 -->
```python
class _ActiveTokenManager(models.Manager):
    """Convenience manager that filters out expired/used tokens."""

    def active(self):
        now = timezone.now()
        return self.filter(used_at__isnull=True, expires_at__gt=now)


class EmailVerificationToken(BaseModel):
    """One-shot email verification token, hashed."""

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="email_verification_tokens",
    )
    token_hash = models.CharField(max_length=64, unique=True, db_index=True)
    expires_at = models.DateTimeField()
    used_at = models.DateTimeField(null=True, blank=True)

    objects = _ActiveTokenManager()

    class Meta:
        db_table = "auth_email_verification_token"
        indexes = [models.Index(fields=["user", "used_at"])]

    @classmethod
    def default_expiry(cls):
        return timezone.now() + timedelta(
            hours=settings.EMAIL_VERIFICATION_TOKEN_TTL_HOURS
        )

    def is_valid(self) -> bool:
        return self.used_at is None and self.expires_at > timezone.now()

    def consume(self) -> None:
        self.used_at = timezone.now()
        self.save(update_fields=["used_at", "updated_at"])
```

- **Lines 32, 48–50:** `token_hash` is indexed and unique (`max_length=64` fits SHA-256 hex). `is_valid()` enforces both "never used" (`used_at is None`) and "not expired" (`expires_at > now`).
- **Lines 57–86** (`PasswordResetToken`) mirror this exact design using `PASSWORD_RESET_TOKEN_TTL_HOURS` (1 hour — shorter because password resets carry higher risk than email confirmation!).

<!-- source: apps/authentication/models.py:89-118 -->
```python
class UserSession(BaseModel):
    """Lightweight session/device record for refresh tokens.

    Created on login, marked revoked on logout. Lets a user see and revoke
    active devices in the dashboard.
    """

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="sessions",
    )
    refresh_jti = models.CharField(max_length=64, unique=True, db_index=True)
    user_agent = models.CharField(max_length=512, blank=True)
    ip_address = models.GenericIPAddressField(null=True, blank=True)
    revoked_at = models.DateTimeField(null=True, blank=True)
    last_seen_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "auth_user_session"
        indexes = [models.Index(fields=["user", "revoked_at"])]
        ordering = ["-created_at"]

    @property
    def is_active(self) -> bool:
        return self.revoked_at is None

    def revoke(self) -> None:
        self.revoked_at = timezone.now()
        self.save(update_fields=["revoked_at", "updated_at"])
```

- **Line 100:** `jti` ("JWT ID") is a unique claim SimpleJWT embeds in every refresh token. Storing `jti` (not the whole refresh token!) links a session row to a specific token without storing a usable credential in `auth_user_session`.
- **Line 102:** `GenericIPAddressField(null=True, blank=True)` accepts both IPv4 and IPv6 addresses, or `None` if no IP is available.

### Piece 2 — `apps/authentication/tokens.py`

<!-- source: apps/authentication/tokens.py:16-51 -->
```python
class CustomTokenObtainPairSerializer(TokenObtainPairSerializer):
    """Extends the default JWT serializer:

    - Enriches the access token with `role`, `email`, `plan`.
    - Rejects inactive or unverified accounts.
    """

    @classmethod
    def get_token(cls, user) -> RefreshToken:
        token = super().get_token(user)
        token["email"] = user.email
        token["role"] = user.role
        token["is_verified"] = user.is_verified
        plan_slug = "free"
        active_sub = getattr(user, "subscriptions", None)
        if active_sub is not None:
            sub = active_sub.filter(status="active").select_related("plan").first()
            if sub:
                plan_slug = sub.plan.slug
        token["plan"] = plan_slug
        return token

    def validate(self, attrs: dict[str, Any]) -> dict[str, Any]:
        data = super().validate(attrs)
        if not self.user.is_active:
            raise AuthenticationFailed("Account is disabled.", code="account_disabled")
        if not self.user.is_verified:
            raise AuthenticationFailed(
                "Email not verified. Please verify your email before logging in.",
                code="email_not_verified",
            )
        # Include user representation alongside tokens
        from apps.users.serializers import UserSerializer

        data["user"] = UserSerializer(self.user).data
        return data
```

- **Lines 25–35:** Customizes JWT creation. `select_related("plan")` fetches `Subscription` and `Plan` in a single SQL JOIN instead of two queries.
- **Line 39:** `super().validate(attrs)` verifies email + password using Django's authentication backend AND calls `get_token()` (and updates `User.last_login` because `UPDATE_LAST_LOGIN=True`).
- **Lines 42–46:** Rejects unverified users with `AuthenticationFailed(..., code="email_not_verified")` (HTTP 401). Notice: `super().validate()` actually minted tokens in memory before line 42 throws them away—still never returned to the client.
- **Line 50:** Attaches `data["user"]` so frontends don't need a second `GET /users/me/` call immediately after logging in.

## If it didn't work

| You see | It means | Fix |
|---|---|---|
| A user upgrades to `pro` and their existing access token still says `"plan": "free"` | JWT claims are frozen at issuance time until the token refreshes or the user logs in again. | Wait for access token refresh (15 min) or re-login; never trust stale JWT `plan` claims for billing enforcement—query the DB! |
| `account_disabled` error code never appears for an inactive user | Django's `ModelBackend.user_can_authenticate()` rejects `is_active=False` during `super().validate(attrs)` before line 40 runs. | Expect SimpleJWT's default 401 `no_active_account` error instead. |
| Calling `EmailVerificationToken.objects.all()` returns already-used tokens | `_ActiveTokenManager` only filters when you explicitly call `.active()`. | Call `token_obj.is_valid()` or `.active()`. |

## Quiz

1. Why is `PASSWORD_RESET_TOKEN_TTL_HOURS` set to `1` while `EMAIL_VERIFICATION_TOKEN_TTL_HOURS` is `24`?
2. Why does `UserSession` store `refresh_jti` instead of the full refresh token string?
3. If a Pro subscription passes `expires_at` before the nightly expiry Celery task runs, what `"plan"` claim does `CustomTokenObtainPairSerializer.get_token()` embed?

---

**Previous:** [4.2 · User selectors, services, and endpoints](02-user-selectors-services-and-endpoints.md) · **Next:** [4.4 · Auth services, views, and session quirks](04-auth-services-views-and-session-quirks.md)

<details><summary>Quiz answers</summary>

1. A stolen password-reset link lets an attacker take over an account completely, so limiting it to 1 hour reduces exposure. Email verification just confirms ownership of an inbox during onboarding, where users may check mail later in the day.
2. `jti` is only an identifier, not a credential. If the `auth_user_session` table leaked, an attacker could not use `refresh_jti` values to mint access tokens.
3. `"pro"`! Line 32 only checks `status="active"` and does not check `expires_at > timezone.now()`, so it relies on the nightly expiry sweep flipping `status` to `"expired"`.

</details>
