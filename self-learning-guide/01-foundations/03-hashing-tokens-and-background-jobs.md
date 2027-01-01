# 1.3 · Hashing, Tokens, and Background Jobs

**Time:** 25 min · **Before this:** [1.2 · Django, DRF, and Layered Architecture](02-django-drf-and-layered-architecture.md) · **Part:** [Part 1](README.md)

**You will learn:**
- Why passwords use slow **Argon2** hashing while random tokens and API keys use fast **SHA-256** hashing
- How **JWTs** (access + refresh tokens, rotation, blacklist) differ from opaque **API keys**
- What **Redis**, **Celery**, **Celery worker**, and **Celery Beat** do in this project

## Read

### Passwords vs tokens: why two kinds of hashing?

A **hash** is a one-way mathematical fingerprint: easy to compute forward (`hash("abc") → "ba7816bf..."`), practically impossible to reverse back to the original secret. If an attacker steals the database, hashes hide the original secrets.

- **Passwords** (chosen by humans, often guessable like `"summer2024"`) need a *deliberately slow, memory-hard* hash called **Argon2** so brute-force guessing is expensive (`config/settings/base.py:157`).
- **Verification tokens, reset tokens, and API keys** (generated randomly with 256 bits of entropy) cannot be guessed by brute force. This repo therefore uses fast **SHA-256** hashing (`apps/common/utils.py:14-16`) so every API request stays fast—and **shows plaintext API keys exactly once** because the database never saves the plaintext!

### JWTs vs API keys

Think of a **JWT (JSON Web Token)** like a stamped concert wristband with your name, role, and expiry time written on it and signed with the venue's secret ink:

- **Access token** (default **15 minutes**): sent in `Authorization: Bearer <access>`. Contains claims (`user_id`, `email`, `role`, `is_verified`, `plan`). The server checks the signature mathematically without needing a database session lookup.
- **Refresh token** (default **7 days**): exchanged at `/api/v1/auth/token/refresh/` to get a new access token. This repo turns on **refresh-token rotation** (each refresh returns a new refresh token) and **blacklisting** (the old refresh token is stored in a revoked list so replays fail).

**Where the analogy stops being true:** A concert wristband is not encrypted—anyone who holds a JWT can Base64-decode and *read* its claims (`email`, `role`, `plan`). They just cannot *change* them without knowing `DJANGO_SECRET_KEY`. Never put secrets like passwords inside a JWT!

An **API key** (`sk_live_<random>`) is like a spare house key cut for a robot script: it does not expire every 15 minutes, carries no claims inside the string, and requires a database lookup (by short prefix + SHA-256 hash) so you can revoke it instantly.

### Redis, Celery, worker, and beat

Sending an SMTP email or summarizing a million log rows can take seconds. Doing that *inside* an HTTP request leaves the user staring at a spinner.

```text
Django view/service
   |-- .delay(user_id=..., token=...) --> [ Redis broker (queue) ]
   |                                              |
   v                                              v
Immediate HTTP response                    Celery worker (runs task)
                                                  ^
                                                  |
                                    Celery beat (nightly alarm clock)
```

- **Redis**: an ultra-fast in-memory key-value store serving two jobs here: cache/rate-limit counters (`REDIS_URL`) and Celery's **message broker** (`CELERY_BROKER_URL`).
- **Celery worker**: a separate Python process waiting for jobs from Redis and executing them.
- **Celery Beat**: a scheduler process that puts periodic tasks (like nightly expiry sweeps and daily usage rollups) into the queue on a timetable.

## Do

1. Inspect `apps/common/utils.py` lines 1–21 and `config/celery.py` (shown below in **Line by line**).
2. Read the **illustrative Python example** below (uses only Python's standard library—safe to run in a Python REPL without touching any repo files!):

```python
import hashlib, secrets

token = secrets.token_urlsafe(32)
digest = hashlib.sha256(token.encode("utf-8")).hexdigest()
print("token length:", len(token))
print("sha256 hex length:", len(digest))
print("same input -> same hash:", digest == hashlib.sha256(token.encode("utf-8")).hexdigest())
```

3. Notice why `token_hash` and `key_hash` in this repo's models both use `max_length=64`!

## Check

- Running the illustrative snippet in Python prints `sha256 hex length: 64` (256 bits ÷ 4 bits per hex character = 64 characters) and `same input -> same hash: True`.
- You should be able to explain why `token` is typically 43 characters while its SHA-256 hex hash is *always* 64 characters.

## Line by line

<!-- source: config/celery.py:1-23 -->
```python
"""Celery application factory.

Tasks are auto-discovered from every Django app in INSTALLED_APPS. Beat schedules
are managed via django-celery-beat so they can be edited in the admin without
redeployment.
"""
from __future__ import annotations

import os

from celery import Celery

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings.development")

app = Celery("saas_backend")
app.config_from_object("django.conf:settings", namespace="CELERY")
app.autodiscover_tasks()


@app.task(bind=True, name="debug.ping")
def ping(self) -> str:  # pragma: no cover - debugging helper
    """Smoke-test task. Returns 'pong'."""
    return "pong"
```

- **Line 13** · Just like `manage.py`, ensures Celery defaults to development settings if the caller did not set `DJANGO_SETTINGS_MODULE`.
- **Lines 15–16** · Creates the Celery app named `"saas_backend"` and loads every Django setting that starts with `CELERY_` (stripping the prefix, so `CELERY_BROKER_URL` becomes Celery's `broker_url`).
- **Line 17** · Automatically finds `tasks.py` inside every app listed in `INSTALLED_APPS`.
- **Lines 20–23** · A tiny smoke-test task (`debug.ping`) that simply returns `"pong"` so an operator can confirm workers are alive.

## If it didn't work

| You see | It means | Fix |
| --- | --- | --- |
| Thinking SHA-256 "encrypts" API keys so the server can decrypt them later | Hashing is one-way; there is no decryption function. | That is why the plaintext API key is returned **only once** at creation (`apps/api_keys/views.py`). |
| Wondering why the server needs both `worker` and `beat` containers | `beat` only *schedules* tasks on time; `worker` actually *executes* them. | Think of `beat` as the alarm clock and `worker` as the person who gets out of bed to do the chore. |

## Quiz

1. Why does this repo use Argon2 for user passwords but SHA-256 for API keys and email tokens?
2. Can a curious user read the `role` and `plan` fields inside their own JWT access token? Could they safely edit `role` to `"admin"` and resend it?
3. Why does `config/celery.py` pass `namespace="CELERY"` to `config_from_object`?

---

**Previous:** [1.2 · Django, DRF, and Layered Architecture](02-django-drf-and-layered-architecture.md) · **Next:** [Part 2 · Config and Runtime](../02-config-and-runtime/README.md)

<details><summary>Quiz answers</summary>

1. Passwords are human-chosen and guessable, so Argon2's slow, memory-hard design defends against brute-force guessing. API keys and tokens are cryptographically random (un-guessable), so fast SHA-256 protects leaked DB rows without slowing down every authenticated API request.
2. Yes, anyone can Base64-decode a JWT and read its payload claims. No, editing `role` to `"admin"` breaks the HMAC-SHA256 signature—the server rejects it unless the attacker also holds `DJANGO_SECRET_KEY`.
3. So Celery reads only settings prefixed with `CELERY_` (like `CELERY_BROKER_URL` and `CELERY_TASK_SERIALIZER`) from Django's settings module without colliding with unrelated Django settings.

</details>
