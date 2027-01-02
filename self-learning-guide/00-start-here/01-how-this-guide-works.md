# 0.1 · How This Guide Works

**Time:** 15 minutes · **Before this:** [Guide home](../README.md) · **Part:** [Part 0](README.md)

**You will learn:**
- How to study this repository without needing to ask an AI what to read next.
- How source markers, predictions, and quiz answers work.
- What was verified directly when this guide was built versus what requires Docker or PostgreSQL.

## Read

Think of this guide like a guided tour of a working kitchen. Instead of memorizing cooking theory in isolation, you walk straight to each station in this exact restaurant, see what sits on the counter, trace an order from the ticket printer to the plate, and notice the one quirky burner that runs cold. The analogy stops where real software needs precision: in code, one line out of order (like middleware running before authentication) silently changes behavior everywhere.

You only need **basic Python** to start: variables, `if`/`else`, loops, functions, dictionaries, lists, and simple classes (`class`, `self`, methods, inheritance). Every web, database, security, or Django concept is explained before it is used.

### How each lesson is structured

| Section | What you do there |
|---|---|
| **Read** | Learn the idea in plain English using small examples and diagrams. |
| **Do** | Open real files or run safe read-only / scratch commands from the repo root. |
| **Check** | Confirm what you saw (and note whether output is verified live or predicted from code). |
| **Line by line** | Walk through verbatim code from this repo and learn *why* each line exists. |
| **If it didn't work** | Match common errors or conceptual mix-ups to clear fixes. |
| **Quiz** | Answer 2–4 reasoning questions. Check your work inside the collapsed **Quiz answers** block at the bottom. |

### Safety rules while learning

- **Keep the repo read-only.** Do not edit files in `apps/`, `config/`, or `tests/` unless you work in a separate copy of the folder.
- **Never paste real secrets.** This guide references `.env.example` variable names and placeholders like `<your_secret>`, never real credentials.
- **Trust code over docs.** Whenever `README.md`, `project_structure.txt`, or a docstring disagrees with executable code, the code wins. Those differences are flagged calmly as learning points.

## Do

1. Work from the repository root (`saas-backend-api/`).
2. Run this read-only check in PowerShell (Windows) or your terminal (macOS/Linux) to see what tools are installed on your machine:

```powershell
python --version; docker --version; pytest --version
```

3. Check that the guide's own link and snippet checker exists at `self-learning-guide/tools/check_guide.py` (you can run it later anytime you wonder if a snippet matches the repo):

```powershell
python self-learning-guide/tools/check_guide.py --guide self-learning-guide --project .
```

## Check

When this guide was built, running the tool check produced:
- **Verified locally:** `Python 3.12.10` is installed.
- **Not installed locally:** `docker` and `pytest` are not on `PATH`, so commands that start containers, run Django migrations, or execute `pytest` could not be run during guide creation. They are included with exact commands from `README.md`, `Makefile`, and `.github/workflows/ci.yml` and marked **predicted from code / not run locally**.
- Running `check_guide.py` should finish with `Errors: 0` and exit code `0`.

Every verbatim repository excerpt in this guide has an HTML comment right above it like:

```markdown
<!-- source: manage.py:1-21 -->
```

That tells you the exact file path (from the repo root) and 1-based line range.

## Line by line

<!-- section-note: omitted Line by line because this orientation lesson introduces how the guide works and has no repository code walkthrough yet -->

This lesson has no repository code excerpt to dissect—you will start reading real repo files in Lesson 0.2 and `manage.py` in Part 2.

## If it didn't work

| You see | It means | Fix |
|---|---|---|
| `docker : The term 'docker' is not recognized` | Docker Desktop (or Docker CLI) is not installed or not on `PATH`. | You can still finish the entire course by reading code and tracing by hand. Install Docker later only if you want to boot the live stack. |
| `pytest : The term 'pytest' is not recognized` | Project dependencies are not installed in your active Python environment. | Do not install packages blindly. Part 2.3 shows the repo's exact Docker and `.venv` setup steps. |
| `python` opens the Microsoft Store or shows Python 3.x older than 3.12 | Another Python alias sits first on `PATH`. | Try `py -3.12 --version` on Windows or install Python 3.12 to match `Dockerfile` and `.github/workflows/ci.yml`. |

## Quiz

1. When `README.md` says one thing and a `.py` file does something slightly different, which one reflects what actually runs?
2. Why does every verbatim code block carry a `<!-- source: path:start-end -->` comment?
3. If Docker and PostgreSQL are not installed on your machine, what can you still verify safely right now?

---

**Previous:** [Part 0 Index](README.md) · **Next:** [0.2 · Project map and features](02-project-map-and-features.md)

<details><summary>Quiz answers</summary>

1. The `.py` file wins. Documentation can fall behind code changes, whereas Python executes the actual source files (and tests check them).
2. It ties the excerpt to the exact file and line range in the repository, so both you and `check_guide.py` can confirm no line was invented, trimmed, or silently changed.
3. You can read every source file, trace logic and data flow step by step, verify verbatim snippets and links with `check_guide.py`, and run isolated standard-library Python snippets in a scratch folder.

</details>
