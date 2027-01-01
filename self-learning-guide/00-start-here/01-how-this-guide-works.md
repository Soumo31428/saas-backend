# 0.1 · How This Guide Works

**Time:** 15 min · **Before this:** [Part 0 Index](README.md) · **Part:** [Part 0](README.md)

**You will learn:**
- What you need to know before starting (basic Python is enough)
- Why every lesson uses the same six sections and keeps the repo read-only
- How to tell **observed** results apart from **predicted** results

## Read

Think of learning a real codebase like visiting an unfamiliar building with a floor map. If you sprint straight into the boiler room without knowing where the lobby, stairs, and emergency exits are, every pipe looks confusing.

This course walks you through `saas-backend-api` floor by floor:

1. **Orientation & Foundations (Parts 0–1)**: the map, plus the web/Django/security ideas assumed by the code.
2. **Wiring & Shared Tools (Parts 2–3)**: settings, URLs, Docker, base classes, error handling, and middleware.
3. **Feature Apps (Parts 4–6)**: users, authentication, subscriptions, API keys, analytics, and dashboards.
4. **Jobs, Deployment & Tests (Part 7)**: Celery background work, production setup, automated tests, and end-to-end traces.

**Where the analogy stops being true:** A building stays still while you walk around, whereas a web backend is dynamic—one HTTP request jumps between multiple files in milliseconds. That is why Parts 3–6 trace *call order* and Appendix B walks through two complete live journeys.

### What you already know vs what we will teach

| Already helpful (basic Python) | Taught from scratch in this guide |
| --- | --- |
| Variables, strings, lists, dictionaries | HTTP requests, status codes, headers, JSON APIs |
| Functions, arguments, return values, `if`/`for` | Django, DRF, ORM models, migrations |
| Basic classes, inheritance, decorators (`@name`) | Hashing, JWT tokens, API keys, RBAC |
| `import` statements and reading tracebacks | PostgreSQL, Redis, Celery, Docker, Nginx, pytest |

### Ground rules for studying safely

- **Do not edit repository files** during learning exercises. If you want to experiment, copy code into a separate temporary folder outside this repo.
- **Never commit or paste real secrets.** In `.env` files, treat values like `DJANGO_SECRET_KEY` and passwords as private.
- **Read evidence labels carefully.** When an output says *observed*, it was actually run in this session. When it says *predicted from code*, it was reasoned from reading the file because the tool or service was unavailable—so you should verify it once your environment is running.

## Do

1. Open the guide home page (`self-learning-guide/README.md`) and skim the roadmap table once.
2. Pick a notebook or Markdown file outside this repository (for example, `notes.md` on your Desktop) and write down one question you hope this codebase will answer for you (such as *"How does login keep my password safe?"* or *"How does the API stop someone from exceeding their Free plan?"*).
3. Keep `self-learning-guide/glossary.md` open in a second tab as you study.

There are no terminal commands to run in this lesson.

## Check

You are ready for Lesson 0.2 when you can answer:

- Which folder holds the learning guide (`self-learning-guide/`)?
- Why you should leave `apps/`, `config/`, and `tests/` untouched during exercises.
- What "predicted from code" means when a lesson describes an API response.

## Line by line

There is no repository code file to walk through line by line in this orientation lesson; code walkthroughs begin in Lesson 1.1.

## If it didn't work

| You see | It means | Fix |
| --- | --- | --- |
| Confused by words like `ORM`, `JWT`, or `middleware` in the overview | Those terms are introduced properly in Part 1. | Skim past them here or peek at [glossary.md](../glossary.md)—you do not need to memorize them yet. |
| Tempted to jump straight to `apps/authentication/views.py` | Views rely on helpers from `config/` and `apps/common/`. | Follow the numbered order so every dependency makes sense before its callers. |

## Quiz

1. Why does this guide cover `apps/common/` (Part 3) *before* `apps/authentication/` (Part 4)?
2. If a lesson labels a `pytest` output as "predicted from code and tests", what should you assume?
3. What should you do if a lesson spots a small bug in `saas-backend-api`?

---

**Previous:** [Part 0 Index](README.md) · **Next:** [0.2 · Setup and Project Map](02-setup-and-project-map.md)

<details><summary>Quiz answers</summary>

1. Because `apps/authentication/` imports and uses helpers from `apps/common/` (like `BaseModel`, `hash_token`, `DomainError`, and `success`). Learning dependencies before callers prevents constant jumping back and forth.
2. That the tests were **not** executed when the guide was written—the expected outcome was derived by reading the source and test files, so you should run them yourself once Docker or PostgreSQL + dependencies are available.
3. Understand *why* it happens as a learning point, and leave the repository unchanged while following the guide. If you want to practice fixing it later, work in a separate copy or branch of your own.

</details>
