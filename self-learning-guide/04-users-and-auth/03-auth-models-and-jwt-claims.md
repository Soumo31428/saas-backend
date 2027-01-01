# 4.3 · Auth Models and Custom JWT Claims

**Time:** 30 min · **Before this:** [4.2 · User Selectors, Services, and Endpoints](02-user-selectors-services-and-endpoints.md) · **Part:** [Part 4](README.md)

**You will learn:**
- How **one-shot tokens** (`EmailVerificationToken` and `PasswordResetToken`) prevent leaks and replay attacks
- How `UserSession` records login devices using a JWT's **`jti`** (JWT ID)
- How `CustomTokenObtainPairSerializer` embeds `email`, `role`, `is_verified`, and `plan` inside every JWT—and blocks unverified logins

## Read

`apps/authentication/models.py` stores three tables:

1. `EmailVerificationToken` (24-hour TTL, hashed, one-shot)
2. `PasswordResetToken` (1-hour TTL, hashed, one-shot)
3. `UserSession` (records `refresh_jti`, `user_agent`, `ip_address`, `revoked_at`, `last_seen_at`)

Think of a **one-shot token** like a movie ticket torn in half at the door: before entering, `used_at` is `None` and `expires_at` is in the future (`is_valid() == True`). Once consumed, `used_at` is stamped with the current time (`consume()`). Presenting the same link again fails immediately!

Meanwhile, `apps/authentication/tokens.py` customizes SimpleJWT's default login serializer so that:

- Every JWT includes **`email`**, **`role`**, **`is_verified`**, and **`plan`** (so downstream services can read claims right off the token without a DB query!).
- Note the subtle staleness trade-off: if a user upgrades from Free to Pro, their *existing* 15-minute access token still carries `"plan": "free"` until refreshed!
- Inactive or unverified accounts are rejected with `401` (`account_disabled` or `email_not_verified`).

## Do

1. Read `apps/authentication/models.py` and `apps/authentication/tokens.py` below.
2. Notice the subtle ordering in `tokens.py:38-45`: `super().validate(attrs)` runs *first* (checking email & password), and `if not self.user.is_verified:` runs *after*. Predict what HTTP response happens if an unverified user submits (a) the wrong password, vs (b) the right password.
3. Also notice `EmailVerificationToken` and `PasswordResetToken` share identical columns and methods—worth observing how simple and explicit (though slightly duplicated) that is.

## Check

- Wrong password for an unverified user → `super().validate(attrs)` fails first with SimpleJWT's default 401 (does not reveal whether the account is verified!).
- Right password for an unverified user → passes `super().validate(attrs)`, then line 41 raises `AuthenticationFailed("Email not verified...", code="email_not_verified")` → HTTP `401`.
- Notice line 39 (`if not self.user.is_active:`): SimpleJWT's default `validate()` already rejects inactive users during authentication, so line 39 acts as an extra belt-and-suspenders guard.

## Line by line

### Piece 1: `apps/authentication/models.py` (one-shot tokens)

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

- **Lines 17–22** · Custom manager adding `.objects.active()` (defined as a helper, though `services.py` currently filters by `token_hash` and calls `.is_valid()` directly).
- **Line 33** · `max_length=64` matches SHA-256 hex length; `unique=True` and `db_index=True` guarantee fast unique lookups.
- **Line 50** · Checks *both* unused (`used_at is None`) and unexpired (`expires_at > timezone.now()`).

### Piece 2: `apps/authentication/models.py` (`UserSession`)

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

- **Line 102** · `refresh_jti` stores the unique JWT ID (`jti` claim) of the refresh token created at login.
- **Line 104** · `GenericIPAddressField(null=True, blank=True)` accepts both IPv4 and IPv6 addresses (and allows `None` when no IP header is present).
- **Lines 113–114** · `is_active` is a derived Python `@property`, not a DB column.

### Piece 3: `apps/authentication/tokens.py`

<!-- source: apps/authentication/tokens.py:1-51 -->
```python
"""Custom JWT serializer that embeds RBAC and subscription claims.

Downstream services can authorize from the JWT payload alone, avoiding a DB
round-trip per request.
"""
from __future__ import annotations

from typing import Any

from rest_framework_simplejwt.serializers import TokenObtainPairSerializer
from rest_framework_simplejwt.tokens import RefreshToken

from apps.common.exceptions import AuthenticationFailed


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

- **Lines 24–35** · Calls `super().get_token(user)` to build the refresh token (SimpleJWT copies custom claims onto the paired access token too), then injects `email`, `role`, `is_verified`, and `plan`.
- **Line 32** · `.select_related("plan")` fetches the subscription and its `Plan` row in **one SQL JOIN** instead of two queries.
- **Line 47** · Lazy import of `UserSerializer` to include the user profile right inside the login response—saving the frontend an extra `GET /users/me/` call!

## If it didn't work

| You see | It means | Fix |
| --- | --- | --- |
| `JWT` still shows `"plan": "free"` right after upgrading to Pro | Claims are baked into the token when issued. | Refresh the token (or re-login) to get updated claims—remember access tokens expire after 15 minutes. |
| Wondering why `apps/authentication/serializers.py:9` re-exports `CustomTokenObtainPairSerializer` | `config/settings/base.py:236` points `TOKEN_OBTAIN_SERIALIZER` to `apps.authentication.serializers.CustomTokenObtainPairSerializer`. | Removing that re-export would break SimpleJWT's dotted-path lookup. |

## Quiz

1. Why does `EmailVerificationToken` store `token_hash` instead of the plaintext token sent in the email?
2. What advantage and what trade-off come from putting `"plan"` inside the JWT payload?
3. Why does `CustomTokenObtainPairSerializer.validate()` call `super().validate(attrs)` *before* checking `self.user.is_verified`?

---

**Previous:** [4.2 · User Selectors, Services, and Endpoints](02-user-selectors-services-and-endpoints.md) · **Next:** [4.4 · Auth Services, Views, and Session Quirks](04-auth-services-views-and-session-quirks.md)

<details><summary>Quiz answers</summary>

1. If an attacker dumps the database, SHA-256 hashes cannot be reversed into clickable verification links. The plaintext only exists transiently in memory and inside the email sent to the user.
2. Advantage: downstream services can read the user's plan without querying the database on every request. Trade-off: the claim can be slightly stale until the 15-minute access token is refreshed or re-issued after a plan change.
3. `super().validate(attrs)` verifies the email/password first and attaches `self.user`. It also prevents revealing whether an email is unverified to someone who only guessed the email without knowing the password.

</details>
