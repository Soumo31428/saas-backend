# 7.4 · Capstone: End-to-End and Next Steps

**Time:** 30 minutes · **Before this:** [7.3 · Tests, factories, linting, and CI](03-tests-factories-and-ci.md) · **Part:** [Part 7](README.md)

**You will learn:**
- How every single app, middleware, service, model, and container connects as one coherent system.
- How to verify your own understanding through three independent tracing challenges.
- What to fix or build next (grounded in real issues and comments we discovered in this repo!).

## Read

Take a step back and look at the entire machine you just learned:

```text
                       ┌───────────────────┐
  Client / Browser ──► │  Nginx (prod :80) │
                       └─────────┬─────────┘
                                 ▼
                       ┌───────────────────┐
                       │ Gunicorn / Django │
                       └─────────┬─────────┘
                                 ▼
  RequestIDMiddleware ──► RequestLoggingMiddleware ──► RequestAnalyticsMiddleware ──► SubscriptionContextMiddleware
                                 │                                  │
                                 ▼                                  │ (on response)
                         config/urls.py                             ▼
              ┌──────────┬───────┼───────┬──────────┐     RequestLog + UsageQuota.F()+1
              ▼          ▼       ▼       ▼          ▼
            auth       users    subs  api_keys  dashboard ──► analytics.selectors (RequestLog & DailyUsage)
              │          │       │       │
              └──────────┴───────┴───────┘
                         │
            ┌────────────┼──────────────┐
            ▼            ▼              ▼
      PostgreSQL 16   Redis 7      Celery worker / beat
     (models + F()   (throttle +   (emails, expiry sweep,
      + constraints)  broker)       daily rollup)
```

### Real-code quirks ledger (everything you caught across this course!)

1. `apps/analytics/middleware.py:58` vs `apps/common/middleware.py:74`: reverse middleware return order forces `RequestLog.response_ms = 0` on every live request.
2. `apps/subscriptions/middleware.py:26-31`: runs *before* DRF lazy auth, so JWT and API-key requests always see `subscription = None` and `subscription_plan_slug = "free"` (affecting `PlanScopedUserThrottle`, `HasActiveSubscription`, and `HasFeature`).
3. `apps/authentication/views.py:97-102` (`RefreshView`): token rotation issues a new `jti` without updating `UserSession.refresh_jti`, so `logout()` after a refresh won't mark the session revoked.
4. `apps/authentication/services.py:169-176` (`revoke_session`): sets `revoked_at` without blacklisting the refresh token in `token_blacklist`.
5. `apps/authentication/services.py:65` (inside `register_user`'s `@transaction.atomic`): dispatches Celery `.delay()` before DB commit (risking `"user not found"` on a fast worker).
6. `apps/authentication/tokens.py:32`: JWT `plan` claim ignores `expires_at` (and line 40 `if not self.user.is_active` is unreachable after `ModelBackend` in `super().validate`).
7. `apps/api_keys/views.py:1`: docstring claims API-key endpoints are JWT-only, yet `authentication_classes` is not restricted — API keys are still accepted there!
8. `apps/api_keys/authentication.py:64`: `auth[0].decode("ascii")` sits outside the `try/except UnicodeDecodeError`.
9. `apps/subscriptions/services.py:102`: `start.replace(year=start.year + 50)` crashes on February 29 leap days; `record_request()` has a tiny check-then-increment race window; `cancel()` on Free resets quota to 0.
10. `config/settings/base.py:271`: hardcodes `CELERY_RESULT_BACKEND = "django-db"`, ignoring `.env.example`'s Redis DB 2 URL.
11. `docker-compose.prod.yml` + `nginx/nginx.conf` + `config/settings/production.py`: `SECURE_SSL_REDIRECT = True` loops on port 80 without upstream TLS; `/app/staticfiles/` lacks a shared volume between `web` and `nginx`.
12. `apps/analytics/selectors.py`: only `monthly_chart()` reads `DailyUsage` (3 of 4 selectors query `RequestLog`); `monthly_chart()` uses `31 * (months - 1)` which can span one extra month.
13. Docs drift: `project_structure.txt` is outdated; `README.md` omits the 3 `/dashboard/system/` endpoints; `LICENSE` file is missing; `HasFeature` docstring shows `HasFeature('api_keys')` instead of `HasFeature.with_key("api_keys")`.
14. `apps/analytics/middleware.py:50`: **Unverified at runtime** whether Django's `request.auth` receives DRF's `APIKey` instance in middleware after `APIView.dispatch()`.

## Do

Before calling yourself done, complete these **three independent tracing challenges** on paper (no files modified!):

1. **Challenge 1 — API-key request trace:** Trace `GET /api/v1/users/me/` with `X-API-Key: sk_live_<your_key>` through every file and function from `config/urls.py` to the JSON response and `RequestLog` write. Then compare your answer with [End-to-End Walkthrough](../appendices/end-to-end-walkthrough.md).
2. **Challenge 2 — Design a fix (on paper):** How would you fix the `RequestLog.response_ms = 0` bug in the smallest possible change?
3. **Challenge 3 — Design a test (on paper):** Write out the assertions you would add to `tests/test_authentication.py` to catch the "logout after token refresh leaves `UserSession` active" bug.

## Check

### Concrete completion criteria

You have mastered this codebase when you can:
- Explain all 7 apps under `apps/` and draw how `View -> Serializer -> Service -> Selector -> Model` connects them.
- Name every database model and its key constraint (`email` unique, `uniq_active_subscription_per_user`, `uniq_quota_per_period`, `key_hash` unique, `uniq_daily_usage_per_user_per_day`).
- Trace both auth schemes (`Authorization: Bearer <jwt>` and `X-API-Key: sk_live_...`) and explain why tokens/keys are SHA-256 hashed while passwords use Argon2.
- Explain why middleware ordering affects `SubscriptionContextMiddleware` and `RequestAnalyticsMiddleware`.
- Describe all 5 CI jobs in `.github/workflows/ci.yml` and list what is *not* tested yet.

### Production readiness checklist (from `README.md` + our audit)

- [ ] Strong unique `DJANGO_SECRET_KEY`, `DJANGO_DEBUG=False`, proper `DJANGO_ALLOWED_HOSTS` and `CORS_ALLOWED_ORIGINS`.
- [ ] Real SMTP credentials + TLS (`EMAIL_USE_TLS=True`) and `SENTRY_DSN` configured.
- [ ] Terminate TLS upstream (or add port 443 to Nginx) so `X-Forwarded-Proto: https` prevents redirect loops.
- [ ] Share `/app/staticfiles/` (and `/app/media/`) volume between `web` and `nginx` — or route `/static/` to WhiteNoise.
- [ ] Create `django-celery-beat` **Periodic tasks** in `/admin/` for `subscriptions.expire_due_subscriptions` and `analytics.rollup_daily_usage`.
- [ ] Add a `RequestLog` retention purge Celery task so the hot table doesn't grow forever.
- [ ] Set up PostgreSQL backups and point-in-time recovery (PITR), and monitor `/health/`.

### Grounded next explorations (great first PRs if you fork this repo!)

1. Fix `response_ms = 0` by timing inside `RequestAnalyticsMiddleware`.
2. Add tests for the untested endpoints listed in Lesson 7.3 (`/users/me/` PATCH, `change-password`, `resend-verification`, `sessions`, `cancel`, `rollup_daily_usage`, `monthly_chart`).
3. Fix `RefreshView` to update `UserSession.refresh_jti`, and make `revoke_session()` blacklist the token too.
4. Move `send_verification_email.delay` into `transaction.on_commit(...)`.
5. Restrict `apps/api_keys/views.py` `authentication_classes = [JWTAuthentication]` (to match its docstring).
6. Resolve the user's plan inside `PlanScopedUserThrottle` (and read `Plan.rate_limit_per_minute` dynamically if desired!).
7. Add a `mypy` job to `.github/workflows/ci.yml` and a real payment webhook (e.g., Stripe) driving `subscribe()`/`cancel()`.

## Line by line

<!-- section-note: omitted Line by line because this capstone lesson synthesizes the whole system and introduces no new repository code excerpt -->

Every source file in the repository has already been walked through in Parts 2–7. Use [Repository Map](../appendices/repository-map.md) whenever you want to jump straight to any file or line range.

## If it didn't work

| You see | It means | Fix |
|---|---|---|
| Stuck on Challenge 1 (where `APIKeyAuthentication` runs) | It's easy to confuse Django middleware with DRF auth. | Remember DRF runs `APIKeyAuthentication.authenticate()` **inside** `APIView.dispatch()`, *after* all 4 custom middlewares' entry code! Check [End-to-End Walkthrough](../appendices/end-to-end-walkthrough.md). |
| Unsure how to fix Challenge 2 | You tried changing `RequestIDMiddleware` by mistake. | Leave `RequestIDMiddleware` alone; record `start = time.monotonic()` inside `RequestAnalyticsMiddleware.__call__` before `self.get_response(request)` and compute elapsed ms right after. |
| Want to run experiments without harming the repo | Editing files directly leaves your repo dirty. | Copy the repository to a separate practice folder (e.g., `saas-backend-api-practice/`) before implementing PR ideas above. |

## Quiz

1. In Challenge 1, which component executes first when `GET /api/v1/users/me/` arrives with `X-API-Key`—`SubscriptionContextMiddleware` or `APIKeyAuthentication`?
2. What is the single smallest edit to fix `RequestLog.response_ms` always being `0`?
3. Name two tasks required *after* deploying `docker-compose.prod.yml` before nightly billing expiry and monthly charts will actually populate.

---

**Previous:** [7.3 · Tests, factories, linting, and CI](03-tests-factories-and-ci.md) · **Appendices:** [Repository Map](../appendices/repository-map.md) · [End-to-End Walkthrough](../appendices/end-to-end-walkthrough.md)

<details><summary>Quiz answers</summary>

1. `SubscriptionContextMiddleware` executes first (on the way into the view, before DRF calls `APIKeyAuthentication.authenticate()` inside `APIView.dispatch()`).
2. Measure `start = time.monotonic()` inside `RequestAnalyticsMiddleware.__call__()` before calling `self.get_response(request)` and compute `int((time.monotonic() - start) * 1000)` right afterward (rather than reading `request._duration_ms` that `RequestLoggingMiddleware` sets later).
3. In Django Admin (`/admin/` -> **Periodic tasks**), schedule both `subscriptions.expire_due_subscriptions` and `analytics.rollup_daily_usage` so Celery Beat triggers them nightly.

</details>
