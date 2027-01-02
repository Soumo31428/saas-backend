# 7.1 · Celery Tasks and Email Templates

**Time:** 25 minutes · **Before this:** [Part 6 Index](../06-analytics-and-dashboard/README.md) · **Part:** [Part 7](README.md)

**You will learn:**
- Every Celery task registered across the repository (five total, including `debug.ping`).
- How `_send_html_email()` sends multipart HTML + plaintext emails using Django templates in `templates/emails/`.
- Why periodic tasks (`expire_due_subscriptions`, `rollup_daily_usage`) **do not run automatically** until you configure them in Django Admin (`django-celery-beat`).

## Read

> **How this repo uses Celery tasks**
> - *Usually in tutorials:* Static `CELERY_BEAT_SCHEDULE` dict in `settings.py`, tasks sometimes receiving model instances or `date` objects.
> - *In this repo:* Tasks accept simple JSON values only (`str(user.id)`, `target_date_iso`), email tasks retry 5× with exponential backoff, task results go to PostgreSQL (`"django-db"`, not Redis DB 2), and Beat schedules are stored in PostgreSQL via `django-celery-beat` (so you must add them in `/admin/`).

Here is the complete inventory of background jobs in this project:

| Task name | File | Triggered by | Retry / behavior |
|---|---|---|---|
| `debug.ping` | `config/celery.py` | Manual smoke test | Returns `"pong"` |
| `authentication.send_verification_email` | `apps/authentication/tasks.py` | `issue_verification_token()` (`.delay`) | `autoretry_for=(Exception,)`, `retry_backoff=True`, `max_retries=5` |
| `authentication.send_password_reset_email` | `apps/authentication/tasks.py` | `request_password_reset()` (`.delay`) | Same exponential backoff, `max_retries=5` |
| `subscriptions.expire_due_subscriptions` | `apps/subscriptions/tasks.py` | **Manual / Beat schedule** | Calls `expire_due_subscriptions()`, returns affected count |
| `analytics.rollup_daily_usage` | `apps/analytics/tasks.py` | **Manual / Beat schedule** | Calls `rollup_daily_usage(target)`, accepts optional ISO date string |

### Important operational detail: Beat schedules aren't seeded!

There is **no** `CELERY_BEAT_SCHEDULE` dictionary in `config/settings/base.py` and no migration/command creating `PeriodicTask` rows! Because `CELERY_BEAT_SCHEDULER = "django_celery_beat.schedulers:DatabaseScheduler"`, someone must log into `/admin/` -> **Periodic tasks** and schedule `subscriptions.expire_due_subscriptions` and `analytics.rollup_daily_usage` after deploying. (Notice `README.md` reminds you of this in the production checklist!)

### Why send both `.txt` and `.html` email?

Some email clients, corporate security gateways, and screen readers prefer plaintext. Sending a **multipart email** (`EmailMultiAlternatives` with plaintext body + `text/html` alternative) delivers rich buttons to Gmail/Outlook while staying readable everywhere else.

## Do

1. Open `apps/authentication/tasks.py`, `apps/subscriptions/tasks.py`, `apps/analytics/tasks.py`, and all five files inside `templates/emails/` (`base.html`, `verification.html`, `verification.txt`, `password_reset.html`, `password_reset.txt`).
2. Check how `verification.html` and `password_reset.html` both reuse `templates/emails/base.html` via Django template inheritance (`{% extends "emails/base.html" %}`).

## Check

Verify in the files you opened:
- `verify_url` strips any trailing slash from `settings.FRONTEND_URL` (`rstrip('/')`) so you never get `http://localhost:3000//verify-email?...`.
- Notice `templates/emails/verification.html:16` says `This link expires in {{ ttl_hours }} hours.` while `password_reset.html:16` says `hour(s).` (since password reset TTL is `1`).
- Both `subscriptions/tasks.py` and `analytics/tasks.py` import their service/selector *inside* the task function body to keep startup imports clean.

## Line by line

### Piece 1 — `apps/authentication/tasks.py`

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

- **Line 29:** `fail_silently=False` is crucial! If SMTP fails, Celery needs the exception to trigger its automatic retry.
- **Lines 33–36:** `retry_backoff=True` adds exponential waiting between retries (roughly 1s, 2s, 4s, 8s, 16s with jitter in Celery), avoiding hammering a struggling mail server.
- **Lines 42–44:** Returns cleanly with a warning if the user was deleted (or not yet committed — recall the `@transaction.atomic` timing note in Lesson 4.4!).
- **Line 45:** Notice `verify_url` points to `FRONTEND_URL` (the frontend UI, default `http://localhost:3000`), which reads `?token=...` from the URL and `POST`s it to `/api/v1/auth/verify-email/`.

### Piece 2 — `templates/emails/verification.html` & `.txt`

<!-- source: templates/emails/verification.txt:1-7 -->
```text
Hi {{ user.first_name|default:user.email }},

Welcome aboard. Confirm your email address to activate your account:

{{ verify_url }}

This link expires in {{ ttl_hours }} hours. If you didn't sign up, ignore this email.
```

- **Line 1:** `|default:user.email` falls back smoothly to the user's email address when `first_name` is blank (remember `first_name` is optional on signup!). `verification.html` uses the same fallback inside `base.html`'s inline-styled HTML table layout (email clients ignore modern CSS Grid/Flexbox!).

### Piece 3 — `apps/subscriptions/tasks.py` & `apps/analytics/tasks.py`

<!-- source: apps/subscriptions/tasks.py:11-18 -->
```python
@shared_task(name="subscriptions.expire_due_subscriptions")
def expire_due_subscriptions_task() -> int:
    """Nightly sweep: expire subscriptions whose end date has passed."""
    from .services import expire_due_subscriptions

    count = expire_due_subscriptions()
    logger.info("Expired %s subscription(s)", count)
    return count
```

<!-- source: apps/analytics/tasks.py:11-21 -->
```python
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

- **Line 12 (`analytics/tasks.py`):** Accepts `target_date_iso: str | None` (ISO string like `"2026-05-15"`, **not** a Python `date` object!) because JSON cannot serialize `datetime.date` natively—same reason `user_id` is passed as `str`!

## If it didn't work

| You see | It means | Fix |
|---|---|---|
| Verification emails never arrive in MailHog (`localhost:8025`) | Either `worker` container isn't running or `EMAIL_HOST` isn't `mailhog` (Docker) / `localhost` (local). | Run `docker compose logs worker` to inspect delivery errors and retries. |
| Expired subscriptions stay `active` overnight | Periodic task wasn't created in Django Admin yet. | Add `subscriptions.expire_due_subscriptions` under **Periodic tasks** in `/admin/`. |
| Backfilling `rollup_daily_usage_task.delay(date(2026, 5, 1))` fails | Raw `date` isn't JSON-serializable. | Pass an ISO string: `.delay("2026-05-01")`. |

## Quiz

1. Why does `_send_html_email()` set `fail_silently=False`?
2. Why does `rollup_daily_usage_task()` take `target_date_iso: str | None` instead of `target_date: date | None`?
3. If you deploy `docker compose up` with zero manual clicks in `/admin/`, will `analytics.rollup_daily_usage` run nightly automatically?

---

**Previous:** [Part 7 Index](README.md) · **Next:** [7.2 · Production topology and security](02-production-topology-and-security.md)

<details><summary>Quiz answers</summary>

1. If `fail_silently=True`, SMTP errors would be swallowed silently and Celery would think the task succeeded—never retrying delivery via `autoretry_for=(Exception,)`.
2. Celery uses JSON serialization (`CELERY_TASK_SERIALIZER = "json"`). A Python `datetime.date` object cannot be encoded directly as JSON, whereas an ISO string like `"2026-05-01"` can.
3. No! There is no static `CELERY_BEAT_SCHEDULE` in settings and no seed command for `django-celery-beat`. Periodic tasks must be added in Django Admin (`/admin/` -> Periodic tasks).

</details>
