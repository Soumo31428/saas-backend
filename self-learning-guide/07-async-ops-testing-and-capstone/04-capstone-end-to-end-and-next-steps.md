# 7.4 · Capstone: Full System and Next Steps

**Time:** 50 min · **Before this:** [7.3 · Tests, Factories, and CI Pipeline](03-tests-factories-and-ci.md) · **Part:** [Part 7](README.md)

**You will learn:**
- How every layer of `saas-backend-api` connects into one coherent system
- How to trace, diagnose, and plan a safe fix using a **scratch-only** engineering challenge
- Concrete completion criteria, a production safety checklist, and real next explorations

## Read

Congratulations—you have walked through every non-migration source module in `saas-backend-api`! Here is the entire system in one glance:

```text
Config & Entry (Part 2)       manage.py / wsgi.py / celery.py / settings/* / urls.py / Docker
        |
Shared Tools (Part 3)         BaseModel / utils / validators / DomainError / exception_handler
                              success() / pagination / permissions / throttle / RequestID & logging
        |
Identity (Part 4)             User + UserManager -> EmailVerification / PasswordReset / UserSession
                              CustomTokenObtainPairSerializer (JWT) + 10 auth endpoints
        |
Billing & Keys (Part 5)       Plan + Subscription (partial unique) + UsageQuota (F() increment)
                              APIKey (sk_live_ prefix + SHA-256 + constant_time_compare)
        |
Observability (Part 6)        RequestLog + DailyUsage + rollup + 5 user / 3 staff dashboard routes
        |
Async, Ops & QA (Part 7)      Celery email & nightly tasks / Gunicorn + Nginx / pytest + CI
```

Now read [Appendix B · End-to-End Walkthroughs](../appendices/end-to-end-walkthrough.md) from top to bottom—you will recognize **every single file, function, header, transaction, and edge case** it names!

### Completion criteria (you finished this guide when you can…)

- [ ] Trace `POST /api/v1/auth/register/` from middleware → URL → serializer → `register_user` → `create_user` → `enroll_in_free_plan` → `issue_verification_token` → Celery email task.
- [ ] Explain why passwords use Argon2 while API keys and reset tokens use SHA-256 (and why API keys are returned once).
- [ ] Explain why `Subscription` uses a partial unique constraint and why `rotate_api_key` revokes the old key before creating the new one.
- [ ] Explain how `_scope(qs, user)` prevents leaking anonymous-only rows on staff dashboards.
- [ ] Name at least **five** real subtleties/doc-vs-code mismatches in this codebase without looking them up (middleware `_duration_ms`, `SubscriptionContextMiddleware` before DRF auth, `CELERY_RESULT_BACKEND`, `RefreshView`/`UserSession` drift, and `nginx.conf` staticfiles volume!).
- [ ] Know which checks run in CI (`.github/workflows/ci.yml`) and which areas still lack tests.

### Production safety checklist (grounded in `README.md` + our findings)

- [ ] Set a strong unique `DJANGO_SECRET_KEY`, `DJANGO_DEBUG=False`, exact `DJANGO_ALLOWED_HOSTS`, and `CORS_ALLOWED_ORIGINS`.
- [ ] Configure real SMTP (`EMAIL_HOST`, `EMAIL_HOST_USER`, `EMAIL_HOST_PASSWORD`, `EMAIL_USE_TLS=True`) and `SENTRY_DSN`.
- [ ] Terminate TLS in front of Nginx and ensure `X-Forwarded-Proto: https` is set (fixes the `SECURE_SSL_REDIRECT` loop).
- [ ] Share a `/app/staticfiles/` volume with Nginx (or route `/static/` to Gunicorn/WhiteNoise).
- [ ] Schedule `subscriptions.expire_due_subscriptions` and `analytics.rollup_daily_usage` in `/admin/` (**Periodic tasks**).
- [ ] Add backups/PITR for PostgreSQL and a retention purge task for `RequestLog`.

## Do

Complete this **independent capstone challenge** on paper (or in a separate scratch copy/branch outside the read-only study workflow—never edit the repo while learning!):

> **Scenario:** A Pro customer reports three things:
> 1. *"Every row in `analytics_request_log` shows `response_ms = 0`!"*
> 2. *"Even though I pay for Pro (`600/min`), I hit `429` after ~60 JWT requests in a minute!"*
> 3. *"I refreshed my access token and then logged out with the new refresh token, but my device still shows `is_active: true` in `/api/v1/auth/sessions/`!"*

For **each** of the three reports:
1. Name the exact file(s) and line number(s) causing it.
2. Explain in two plain-English sentences *why* it happens.
3. Sketch the smallest safe change you would make in a future fork/branch, and write down one `pytest` assertion that would prove your fix works!

## Check

Compare your diagnostic plan against the verified source locations:

1. **`response_ms = 0`**: `config/settings/base.py:95-96`, `apps/common/middleware.py:74`, `apps/analytics/middleware.py:58`. Fix direction: measure timing inside `RequestAnalyticsMiddleware` (or move `RequestAnalyticsMiddleware` before `RequestLoggingMiddleware` so logging finishes its `duration_ms` first!). Test: make a request and assert `RequestLog.objects.last().response_ms >= 0` (and verify timing comes from the measurement hook, e.g., by mocking `time.monotonic`).
2. **Pro user gets `60/min`**: `config/settings/base.py:97`, `apps/subscriptions/middleware.py:23-31`, `apps/common/throttling.py:36-40`. Fix direction: resolve the plan slug lazily *inside* `PlanScopedUserThrottle` (after DRF authenticates `request.user`!)—or read it from JWT claims / cached DB lookup. Test: enable `PlanScopedUserThrottle` in a test override, issue 65 requests as a Pro JWT user, and assert they are not throttled with `429`.
3. **Session stays `is_active: true` after refresh + logout**: `apps/authentication/views.py:97-102` and `apps/authentication/services.py:156-165`. Fix direction: override `RefreshView.post` to extract the old and new `jti`, update `UserSession.refresh_jti` atomically (and optionally wrap in `success()` if desired). Test: login → refresh → logout with new refresh → assert `UserSession.objects.get(user=user).is_active is False`.

## Line by line

<!-- section-note: capstone lesson synthesizes previously inspected code across Parts 2-7; see Appendix B for the full line-level request traces -->

Rather than re-quoting code you already inspected line by line in Parts 2–7, keep these three anchor files open side by side as you review your capstone answers:

- `config/settings/base.py:83-98` — the middleware onion that explains bugs #1 and #2.
- `apps/authentication/views.py:64-103` & `apps/authentication/services.py:143-176` — the session lifecycle behind bug #3.
- `tests/test_dashboard.py:64-127` — an example of a strong test that asserts *scope* (seeing another user's rows) rather than just `status_code == 200`.

## If it didn't work

| You see | It means | Fix |
| --- | --- | --- |
| Overwhelmed trying to fix all gaps at once | Real codebases always have backlog items. | Work in one tiny branch/PR per fix, starting with a failing test first! |
| Wanting to re-verify your guide after modifying code later | Source excerpts must match line numbers exactly. | Run `python self-learning-guide/tools/check_guide.py --project .` from the repo root. |

## Quiz

1. Which single architectural fix would let `HasActiveSubscription`, `HasFeature`, and `PlanScopedUserThrottle` all work accurately for JWT and API-key callers?
2. If you want to practice building a real new feature on a fork of this repo, which **safe, small** feature listed in `README.md`'s production checklist could you add using only patterns already in this codebase?
3. When you run `python self-learning-guide/tools/check_guide.py --project .` after reading, what does it check—and what does it *not* check?

---

**Previous:** [7.3 · Tests, Factories, and CI Pipeline](03-tests-factories-and-ci.md) · **Next:** [Guide Home](../README.md) (Course Complete!)

<details><summary>Quiz answers</summary>

1. Resolving the active subscription *after* DRF authentication runs (e.g., via a shared helper cached on `request`, called lazily inside permissions/throttles rather than in Django middleware before DRF authenticates).
2. A Celery purge task for `RequestLog` retention (e.g., `analytics.purge_old_request_logs(days=90)`), mirroring `apps/analytics/tasks.py` and `apps/analytics/selectors.py`—plus a unit test proving rows older than `N` days are deleted while newer rows and `DailyUsage` stay intact!
3. `check_guide.py` checks that `<!-- source: ... -->` excerpts match exact host repository lines, relative links resolve, and lesson headings exist. It does **not** prove the prose explanations are right or run the Django app/tests.

</details>
