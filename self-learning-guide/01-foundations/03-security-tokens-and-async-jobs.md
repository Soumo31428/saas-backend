# 1.3 · Security, Tokens, and Background Jobs

**Time:** 20 minutes · **Before this:** [1.2 · Django, DRF, and layered architecture](02-django-drf-and-layers.md) · **Part:** [Part 1](README.md)

**You will learn:**
- The difference between encryption, password hashing (Argon2), and token hashing (SHA-256).
- How JWT access/refresh tokens, refresh rotation, and API keys work.
- Why this repo uses UUID primary keys, atomic DB transactions, Redis, and Celery.

## Read

Here are six building blocks used across almost every app in this repository:

### 1. Hashing vs Encryption (and why Argon2 ≠ SHA-256)

Imagine a blender (a **hash function**) versus a locked safe (encryption). With a safe, anyone with the key can open it and read the original paper. With a blender, you get a fixed-size fingerprint you **cannot** reverse back to the original secret.

Where the analogy stops: computers can run fast blenders billions of times per second to guess weak passwords! That is why this repo picks **two different hash functions**:

| Secret type | Tool used here | Why |
|---|---|---|
| User passwords | **Argon2** (`Argon2PasswordHasher`) | Intentionally slow and memory-heavy to block brute-force guessing on short human passwords. |
| API keys, email-verification tokens, password-reset tokens | **SHA-256** (`hashlib.sha256`) | These values come from `secrets.token_urlsafe(32)` (256 bits of true randomness — unguessable!), so fast SHA-256 is safe and quick on every API request. |

### 2. Constant-time comparison

A normal `==` check stops at the first mismatched character. In theory, an attacker measuring tiny nanosecond timing differences could guess a secret character by character (**timing attack**). Python's `hmac.compare_digest()` always checks the full length before returning `True`/`False`.

### 3. JWT (JSON Web Token)

A **JWT** is a signed wristband stamped at login: `header.payload.signature` (three base64url strings joined by dots).
- Anyone can *decode* the payload and read claims like `role: "customer"` or `plan: "pro"` — **never put secrets inside a JWT payload!**
- Nobody can *forge* or edit a claim without knowing the server's `SECRET_KEY` to recompute the `HS256` signature.
- **Access token** (short-lived, default **15 minutes**): sent on every API request (`Authorization: Bearer <access>`).
- **Refresh token** (longer-lived, default **7 days**): used only at `/auth/token/refresh/` to get a new access token. With **rotation + blacklisting**, each refresh gives you a new refresh token and blocks the old one so stolen old tokens stop working. *In this repo, `RefreshView` does not yet update `UserSession` with the new refresh ID (you'll see that quirk in Lesson 4.4).*

### 4. UUID primary keys

Instead of sequential integers (`1, 2, 3...`), user-facing records use **UUIDv4** (e.g., `550e8400-e29b-41d4-a716-446655440000`). Sequential IDs leak how many users/keys you have and encourage guessing `/sessions/4/`. UUIDs are random 128-bit IDs.

### 5. Database transactions (`@transaction.atomic`)

A **transaction** works like a bank transfer: debit Account A and credit Account B **together**. If step 2 crashes, PostgreSQL **rolls back** step 1 so you never end up with missing money (or, in this repo, a user with no `Free` plan or a revoked API key with no replacement).

### 6. Redis and Celery (background jobs)

Sending an SMTP email takes hundreds of milliseconds—or fails if the mail server hiccups. Instead of freezing the user's signup request:
1. Django drops a small JSON job message into **Redis** (the **broker**, acting like a ticket rail in a restaurant).
2. A separate **Celery worker** process picks tickets off Redis and executes Python functions (`send_verification_email`, `rollup_daily_usage_task`).
3. **Celery Beat** acts like a wall clock, placing scheduled tickets onto Redis (nightly expiry sweep, nightly daily rollup).
4. **Redis** is also used separately as Django's **cache** (`db 0`), holding DRF rate-limit counters.

## Do

Run this safe standard-library command that mirrors the exact math in `apps/api_keys/models.py` (`generate_plaintext_key`, `split_prefix`, `compute_hash`) and `apps/common/utils.py` (`hash_token`, `constant_time_compare`) — no repo files touched, no real keys created:

```powershell
python -c "import hashlib, hmac, secrets, uuid; key = 'sk_live_' + secrets.token_urlsafe(32); prefix = key[:12]; h = hashlib.sha256(key.encode('utf-8')).hexdigest(); print('len(key)=', len(key), 'prefix=', prefix, 'len(hash)=', len(h), 'match=', hmac.compare_digest(h, hashlib.sha256(key.encode('utf-8')).hexdigest()), 'uuid=', uuid.uuid4())"
```

## Check

Look for:
- `len(key)= 51` (`"sk_live_"` = 8 chars + 32 random URL-safe bytes encoded to 43 chars)
- `prefix=` 12 characters starting with `sk_live_` (matches `PREFIX_LEN_FOR_DISPLAY = 12` in `apps/api_keys/models.py:14`)
- `len(hash)= 64` (matches `max_length=64` on `APIKey.key_hash` and both token models)
- `match= True`
- A random 36-character UUID4 string with hyphens (like every `BaseModel.id`).

## Line by line

Here is how the repo turns those exact built-in Python tools into reusable helpers in `apps/common/utils.py`.

<!-- source: apps/common/utils.py:9-21 -->
```python
def generate_secure_token(num_bytes: int = 32) -> str:
    """Generate a URL-safe random token (e.g., for email verification)."""
    return secrets.token_urlsafe(num_bytes)


def hash_token(token: str) -> str:
    """SHA-256 hash of a token for safe DB storage."""
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def constant_time_compare(a: str, b: str) -> bool:
    """Timing-attack-resistant string equality check."""
    return hmac.compare_digest(a.encode("utf-8"), b.encode("utf-8"))
```

- **Lines 9–11:** Uses `secrets` (cryptographically strong randomness), **never** `random` (which is predictable). URL-safe output contains only letters, digits, `-`, and `_`, so it works cleanly inside `?token=...` links.
- **Lines 14–16:** Always encodes the Python `str` to UTF-8 `bytes`, hashes it with SHA-256, and returns a 64-character hex string. Storing only this hash means a stolen database backup cannot be used to verify accounts or impersonate API keys.
- **Lines 19–21:** Wraps `hmac.compare_digest()` so comparing two hashes doesn't exit early on the first wrong character.

## If it didn't work

| You see | It means | Fix |
|---|---|---|
| Thinking a JWT payload is encrypted | Confusing *signing* (tamper-proof) with *encryption* (secret). | Base64 decoding exposes JWT claims to anyone holding the token. Only store non-secret claims (`email`, `role`, `plan`, `is_verified`). |
| Wondering why `hash_token` doesn't use Argon2 | Argon2 is great for weak human passwords. | High-entropy random tokens (`secrets.token_urlsafe(32)`) cannot be brute-forced, and running Argon2 on every API-key request would waste CPU and slow every endpoint. |
| Thinking Celery runs inside `runserver` | Celery is a separate OS process in real deployments. | Only in `config/settings/test.py` (`CELERY_TASK_ALWAYS_EAGER = True`) do tasks run inline during tests. |

## Quiz

1. Why does this repo use Argon2 for user passwords, but SHA-256 for API keys and email-verification tokens?
2. If someone steals the `auth_email_verification_token` table from PostgreSQL, why can't they click every user's verification link?
3. What job does Redis play in **both** rate throttling and Celery?

---

**Previous:** [1.2 · Django, DRF, and layered architecture](02-django-drf-and-layers.md) · **Next:** [Part 2 · Config and Runtime](../02-config-and-runtime/README.md)

<details><summary>Quiz answers</summary>

1. Human passwords can be short or guessable, so Argon2's slow, memory-hard design frustrates brute-force attacks. API keys and verification tokens have 256 bits of cryptographic randomness, so SHA-256 is already infeasible to reverse and much faster on every request.
2. The table stores only `token_hash` (a one-way SHA-256 digest), not the plaintext token. Without the original random token, you cannot reconstruct the link.
3. In rate throttling (`db 0`), Redis acts as Django's shared cache storing request counters per user/plan bucket. In Celery (`db 1`), Redis acts as the message broker queuing background tasks for workers to execute.

</details>
