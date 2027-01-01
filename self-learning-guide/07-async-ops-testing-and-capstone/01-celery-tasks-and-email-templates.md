# 7.1 · Celery Tasks and Email Templates

**Time:** 25 min · **Before this:** [Part 7 Index](README.md) · **Part:** [Part 7](README.md)

**You will learn:**
- All four Celery `@shared_task` jobs defined across the repository
- How `_send_html_email` sends both plaintext and HTML alternatives safely
- Why email tasks enable exponential-backoff retries (`retry_backoff=True`, `max_retries=5`)
- Why `celery beat` schedules live in the database (`django-celery-beat`) rather than hardcoded in Python

## Read

Four background tasks live across three apps (auto-discovered by `config/celery.py:17`, plus `debug.ping`):

| Task name | File | Triggered by | Calls service / selector |
| --- | --- | --- | --- |
| `authentication.send_verification_email` | `apps/authentication/tasks.py` | On demand (`.delay(...)` from `issue_verification_token`) | `_send_html_email` + `templates/emails/verification.{txt,html}` |
| `authentication.send_password_reset_email` | `apps/authentication/tasks.py` | On demand (`.delay(...)` from `request_password_reset`) | `_send_html_email` + `templates/emails/password_reset.{txt,html}` |
| `subscriptions.expire_due_subscriptions` | `apps/subscriptions/tasks.py` | Nightly via Celery Beat (`DatabaseScheduler`) | `apps.subscriptions.services.expire_due_subscriptions` |
| `analytics.rollup_daily_usage` | `apps/analytics/tasks.py` | Nightly via Celery Beat (`DatabaseScheduler`) | `apps.analytics.selectors.rollup_daily_usage` |

### Why pass `user_id: str` instead of a `User` object?

Remember `config/settings/base.py:274` sets `CELERY_TASK_SERIALIZER = "json"`. A Django `User` model instance cannot be serialized to JSON, and passing stale objects risks mailing an old email address. Passing `user_id=str(user.id)` keeps the queue payload tiny and forces the worker to re-read the fresh row from PostgreSQL!

### Two versions of every email

`templates/emails/` uses Django template inheritance: `base.html` supplies the centered dark-header card layout, and both `verification.html` and `password_reset.html` extend it (`{% extends "emails/base.html" %}`). Matching `.txt` templates exist so email clients that block HTML still display a clean clickable link!

*(Note: `expire_due_subscriptions` and `rollup_daily_usage` are **not** hardcoded into `CELERY_BEAT_SCHEDULE` in `settings/`. As `README.md` explains, you create their schedules in Django admin under **Periodic tasks** using `django-celery-beat`.)*

## Do

1. Read `apps/authentication/tasks.py`, `apps/subscriptions/tasks.py`, and `apps/analytics/tasks.py` below.
2. Open `templates/emails/base.html`, `verification.html`, `verification.txt`, `password_reset.html`, and `password_reset.txt`.
3. Notice one subtle detail on `apps/authentication/tasks.py:32-38`: `autoretry_for=(Exception,)` retries *any* exception up to 5 times with exponential backoff—even a permanent template typo! In real systems, teams often narrow `autoretry_for` to transient network/SMTP exceptions (like `SMTPException`, `ConnectionError`).

## Check

- Notice `apps/subscriptions/tasks.py:14` and `apps/analytics/tasks.py:16` import their service/selector *inside* the task function (avoiding import-order issues when Celery loads tasks).
- Notice `apps/analytics/tasks.py:12` accepts `target_date_iso: str | None = None` (ISO string like `"2026-05-10"`, **not** a Python `date` object) so the argument survives JSON serialization!

## Line by line

### Piece 1: `apps/authentication/tasks.py`

<!-- source: apps/authentication/tasks.py:19-55 -->
```python
def _send_html_email(*, subject: str, to: str, template: str, context: dict) -> None:
    text_body = render_to_string(f"emails/{template}.txt", context)
    html_body = render_to_string(f"emails/{template}.html", context)
    msg = EmailMultiAlternatives(
        subject=subject,
        body=text_body,
        from_email=settings.DEFAULT_FROM_EMAIL,
        to=[to],
    )
    msg.attach_alternative(html_body, "text/html")
    msg.send(fail_silently=False)


@shared_task(
    bind=True,
    autoretry_for=(Exception,),
    retry_backoff=True,
    retry_kwargs={"max_retries": 5},
    name="authentication.send_verification_email",
)
def send_verification_email(self, *, user_id: str, token: str) -> None:
    """Send the email verification message."""
    user = User.objects.filter(id=user_id).first()
    if not user:
        logger.warning("send_verification_email: user %s not found", user_id)
        return
    verify_url = f"{settings.FRONTEND_URL.rstrip('/')}/verify-email?token={token}"
    _send_html_email(
        subject="Verify your email address",
        to=user.email,
        template="verification",
        context={
            "user": user,
            "verify_url": verify_url,
            "ttl_hours": settings.EMAIL_VERIFICATION_TOKEN_TTL_HOURS,
        },
    )
```

- **Lines 21–28** · Uses `EmailMultiAlternatives` with plaintext as the primary body and HTML attached as an alternative. `fail_silently=False` ensures SMTP errors raise so Celery's retry logic triggers!
- **Lines 40–43** · If the user was deleted (or the DB transaction hasn't committed yet—Lesson 4.4!), logs a warning and returns silently instead of crashing.
- **Line 44** · `.rstrip('/')` avoids double slashes (`http://localhost:3000//verify-email?...`) if `FRONTEND_URL` ends with `/`.

### Piece 2: `apps/subscriptions/tasks.py` & `apps/analytics/tasks.py`

<!-- source: apps/subscriptions/tasks.py:1-18 -->
```python
"""Subscription background tasks."""
from __future__ import annotations

import logging

from celery import shared_task

logger = logging.getLogger(__name__)


@shared_task(name="subscriptions.expire_due_subscriptions")
def expire_due_subscriptions_task() -> int:
    """Nightly sweep: expire subscriptions whose end date has passed."""
    from .services import expire_due_subscriptions

    count = expire_due_subscriptions()
    logger.info("Expired %s subscription(s)", count)
    return count
```

<!-- source: apps/analytics/tasks.py:1-21 -->
```python
"""Analytics background jobs."""
from __future__ import annotations

import logging

from celery import shared_task

logger = logging.getLogger(__name__)


@shared_task(name="analytics.rollup_daily_usage")
def rollup_daily_usage_task(target_date_iso: str | None = None) -> int:
    """Compute DailyUsage rows for yesterday (or a specific date)."""
    from datetime import date as date_cls

    from .selectors import rollup_daily_usage

    target = date_cls.fromisoformat(target_date_iso) if target_date_iso else None
    n = rollup_daily_usage(target)
    logger.info("Rolled up DailyUsage for %s user(s)", n)
    return n
```

- **Explicit `name=`** · Stable task names (`"subscriptions.expire_due_subscriptions"`) stay valid in `django-celery-beat` even if you rename the Python function later.
- **Thin wrappers** · All business logic stays in `services.py` and `selectors.py`, keeping tasks trivial to read and test without Celery running.

### Piece 3: `templates/emails/verification.txt`

<!-- source: templates/emails/verification.txt:1-7 -->
```text
Hi {{ user.first_name|default:user.email }},

Welcome aboard. Confirm your email address to activate your account:

{{ verify_url }}

This link expires in {{ ttl_hours }} hours. If you didn't sign up, ignore this email.
```

- **Line 1** · Django template filter `|default:user.email` falls back gracefully to the email address if `first_name` is blank.

## If it didn't work

| You see | It means | Fix |
| --- | --- | --- |
| Nightly expiry or rollup never runs automatically | `DatabaseScheduler` has no pre-seeded rows. | Create Periodic tasks in `/admin/` pointing to `subscriptions.expire_due_subscriptions` and `analytics.rollup_daily_usage`. |
| `send_verification_email` fails with `EncodeError` | A non-JSON argument (like a `UUID` object instead of `str(user.id)`) was passed to `.delay(...)`. | Convert UUIDs and dates to strings before calling `.delay(...)`. |

## Quiz

1. Why does `send_verification_email` take `user_id: str` instead of passing the `User` object directly?
2. Why does `msg.send(fail_silently=False)` matter when combined with `@shared_task(autoretry_for=(Exception,), ...)`?
3. Where are the schedules for `expire_due_subscriptions` and `rollup_daily_usage` configured in this repository?

---

**Previous:** [Part 7 Index](README.md) · **Next:** [7.2 · Production Topology and Security](02-production-topology-and-security.md)

<details><summary>Quiz answers</summary>

1. `CELERY_TASK_SERIALIZER` is `"json"`, which cannot serialize Django model instances or raw `UUID` objects, and passing just the ID ensures the worker loads fresh data from PostgreSQL.
2. If `fail_silently=True` were used, SMTP errors would be swallowed silently and Celery would think the email succeeded instead of retrying up to 5 times with backoff.
3. They are **not** hardcoded in Python; `CELERY_BEAT_SCHEDULER` uses `django-celery-beat`'s `DatabaseScheduler`, so schedules are created and edited in Django admin under **Periodic tasks**.

</details>
