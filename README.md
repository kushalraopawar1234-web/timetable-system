# Automated Timetable & Classroom Allocation System

A complete, deployable prototype that turns departments, teachers, sections, subjects,
rooms and teaching assignments into a clash-free weekly timetable. Scheduling is a
constraint-satisfaction problem: a hand-written backtracking solver (MRV + degree
tie-break + LCV + forward checking) produces a hard-feasible solution, then simulated
annealing reduces the weighted soft-constraint cost. A genetic algorithm is included as
a comparison baseline, and an optional OR-Tools CP-SAT adapter is provided.

Hard constraints are **never** traded for soft score. Generation returns HTTP 422 with
structured, machine-readable reasons instead of hanging or persisting an invalid result.

[![Deploy to Render](https://render.com/images/deploy-to-render-button.svg)](https://render.com/deploy?repo=https://github.com/kushalraopawar1234-web/timetable-system)

Repo: <https://github.com/kushalraopawar1234-web/timetable-system>

**Live prototype:** <https://timetable-studio-2jbx.onrender.com>

The live service runs on Render (Oregon) and stores data in a hosted **Supabase
PostgreSQL 17** project (`us-west-1`), reached through the Supavisor **session pooler**
on port 5432. The earlier Render free Postgres instance was only a bootstrap database
and is no longer used by the app.

---

## Contents

- [Architecture](#architecture)
- [Stack](#stack)
- [Repository layout](#repository-layout)
- [Quick start](#quick-start)
- [Domain model](#domain-model)
- [Constraints](#constraints)
- [Solver](#solver)
- [API](#api)
- [Frontend](#frontend)
- [Tests](#tests)
- [Benchmarks](#benchmarks)
- [Deployment](#deployment)
- [5-step demo](#5-step-demo)
- [Problem statement](docs/PROBLEM_STATEMENT.md)
- [Team work division](docs/TEAM_WORK_DIVISION.md)
- [Assumptions & limitations](#assumptions--limitations)
- [Troubleshooting](#troubleshooting)

---

## Architecture

```mermaid
flowchart LR
    B["Browser<br/>React + Vite + Tailwind"] -->|"/api/v1 JSON"| A["FastAPI app<br/>routers · schemas · auth"]
    A --> S["Services<br/>problem builder · timetable ops<br/>absence · exports · jobs"]
    S --> C["CSP solver package<br/>prevalidate · backtracking<br/>hard checker · soft score<br/>annealing · GA · OR-Tools"]
    S --> O["SQLAlchemy 2.x ORM<br/>small pooled connections"]
    O -->|"psycopg 3 · :6543"| P[("Supabase PostgreSQL<br/>Supavisor pooler")]
    A -->|"serves frontend/dist"| B
```

Single Render web service: FastAPI serves `/api/v1/*`, `/health`, `/api/docs`, and the
built SPA from `frontend/dist` at `/`. There is no second host and no local database.
The solver package is pure Python and independent of FastAPI/SQLAlchemy, which keeps it
unit-testable and benchmarkable without a database.

---

## Stack

| Layer | Choice |
| --- | --- |
| Language | Python 3.11 on Render (3.10+ locally) |
| API | FastAPI 0.115, Uvicorn, Pydantic 2.10 |
| ORM / migrations | SQLAlchemy 2.0, Alembic 1.14, psycopg 3 |
| Database | **Supabase PostgreSQL only** via Supavisor (no SQLite, ever) |
| Frontend | React 18, Vite 5, TypeScript, Tailwind 3, Recharts |
| Auth | JWT (PyJWT) + PBKDF2 password hashing from the standard library |
| Exports | openpyxl (Excel), reportlab (PDF) |
| Tests | pytest, httpx/TestClient |
| Hosting | Render blueprint (`render.yaml`) |

---

## Repository layout

```text
timetable-system/
├─ backend/
│  ├─ app/
│  │  ├─ main.py                 # app factory, router wiring, SPA mount
│  │  ├─ config.py               # env-only settings + fail-fast URL validation
│  │  ├─ db.py                   # psycopg pool, prepare_threshold=None
│  │  ├─ models.py               # 15 tables
│  │  ├─ schemas.py              # Pydantic v2 request/response models
│  │  ├─ errors.py               # uniform {ok:false,reasons:[...]} errors
│  │  ├─ middleware.py           # REQUIRE_AUTH gate + admin/HOD/teacher roles
│  │  ├─ routers/                # entities, timetables, absence, exports, …
│  │  ├─ services/               # ORM↔solver bridge, ops, jobs, Excel, exports
│  │  └─ solver/                 # prevalidate, backtracking, hard, soft, GA, SA
│  ├─ alembic/versions/0001_initial.py
│  ├─ tests/                     # hard constraints, prevalidator, property, API
│  ├─ requirements.txt
│  └─ pytest.ini
├─ frontend/                     # 8 pages, built into frontend/dist
├─ scripts/
│  ├─ benchmark.py               # CLI solver benchmark → CSV + Markdown
│  └─ verify_deployment.py       # end-to-end checks against a live URL
├─ docs/benchmark.md             # committed benchmark evidence
├─ render.yaml
├─ .env.example
└─ README.md
```

---

## Quick start

### 1. Supabase project

1. Create a project at <https://supabase.com>.
2. **Project Settings → Database → Connection pooling**. Copy two strings:
   - **Transaction mode, port 6543** → `DATABASE_URL` (application)
   - **Session mode, port 5432** → `MIGRATION_DATABASE_URL` (Alembic)
3. Append `?sslmode=require` if the dashboard omits it.

The direct host `db.<ref>.supabase.co` is IPv6-only and will not work on Render.
This project refuses to start with a direct host, a localhost host, or SQLite.

### 2. Backend environment

```powershell
cd timetable-system
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r backend/requirements-dev.txt
Copy-Item .env.example .env
# edit .env: DATABASE_URL, MIGRATION_DATABASE_URL, JWT_SECRET
```

Settings are read from the environment (and `.env` in development). Nothing secret is
committed.

### 3. Migrate, run

```powershell
cd backend
..\.venv\Scripts\alembic upgrade head
..\.venv\Scripts\uvicorn app.main:app --reload --port 8000
```

Open <http://127.0.0.1:8000/api/docs>. In another terminal:

```powershell
cd frontend
npm install
npm run dev        # http://localhost:5173, proxies /api to :8000
```

For a production-like single service:

```powershell
cd frontend; npm run build
cd ../backend; ..\.venv\Scripts\uvicorn app.main:app --port 8000
# then open http://127.0.0.1:8000/ — the SPA is served from / 
```

> If `frontend/dist` is absent the root returns a small JSON document and the API
> remains fully usable.

---

## Domain model

15 tables, all created by the single handwritten Alembic migration `0001_initial`:

| Table | Purpose |
| --- | --- |
| `departments` | Name/code; parents teachers, sections, subjects, rooms |
| `teachers` | Department FK, daily/weekly period limits |
| `teacher_availability` | Explicit unavailable slots (unique `teacher,day,period`) |
| `teacher_preferences` | Preferred slots with weight (unique `teacher,day,period`) |
| `sections` | Department FK, semester, strength |
| `subjects` | Code/name, `is_lab`, `periods_per_week`, `lab_block_size` |
| `teaching_assignments` | Subject × section → teacher (unique pair) |
| `rooms` | Capacity, `is_lab`, optional department ownership |
| `time_config` | Single row: days/week, periods/day, break-after periods |
| `timetables` | Snapshot, solver, seed, timing, hard/soft scores |
| `timetable_entries` | One row per period; denormalised teacher/section/subject/room FKs |
| `absences` | Teacher absence range + audit record |
| `solver_jobs` | Background generation status/result/error |
| `app_settings` | Soft-constraint weights (`soft_weights` key) |
| `users` | Admin / HOD / Teacher JWT accounts |

Key integrity rules: foreign keys with `ON DELETE RESTRICT` where data loss would be
dangerous, unique `(teacher, day, period)` for availability/preferences, unique
`(section, subject)` assignments, and indexes on every FK plus
`(timetable, day, period)`. Lab entries share a `block_id` and carry
`block_index`/`block_size`; the denormalised teacher/section columns make teacher and
section views cheap without joins through assignments.

---

## Constraints

### Hard constraints (authoritative checker: `solver/hard.py`)

1. No teacher double-booking.
2. No section double-booking.
3. No room double-booking.
4. Lab sessions use lab rooms; theory uses non-lab rooms.
5. Room capacity ≥ section strength.
6. Teacher availability respected.
7. Exact required periods per assignment (`periods_per_week`), counted per period.
8. Lab blocks are contiguous, fit inside `days × periods`, and never cross a break.

Additional hard guards (same checker, same 422 path):

- Teacher daily and weekly maximum periods.
- Valid block size / subject-kind consistency.
- Unknown references and duplicate sessions.
- Optional strict room ownership (`strict_room_ownership`, off by default).

Violation codes include `TEACHER_CLASH`, `SECTION_CLASH`, `ROOM_CLASH`,
`WRONG_ROOM_TYPE`, `ROOM_CAPACITY`, `TEACHER_UNAVAILABLE`,
`ASSIGNMENT_PERIOD_COUNT`, `BLOCK_CROSSES_BREAK`, `TEACHER_DAILY_LIMIT`,
`TEACHER_WEEKLY_LIMIT`, `DUPLICATE_SESSION`, and `NO_FEASIBLE_SCHEDULE`.

### Soft constraints (weighted **cost**, lower is better)

| Key | Default weight | Penalty |
| --- | ---: | --- |
| `consecutive` | 1.0 | 3+ consecutive teaching periods for a section |
| `preference` | 1.0 | Assignment placed against a teacher preference |
| `balance` | 0.5 | Variance of daily load across weekdays |
| `idle_gap` | 0.5 | Idle periods between a section's first and last class |
| `same_subject_same_day` | 1.0 | Same subject twice on one day |

Weights are stored in `app_settings` and editable via `GET/PUT /api/v1/settings`.
Generation accepts an `optimize` flag and budget; `POST /optimize` re-runs annealing on
an existing timetable and persists only a hard-feasible improvement.

### Pre-validator

`POST /api/v1/validate` returns HTTP 200 with an `{ok, reasons, stats}` report.
`POST /api/v1/timetables/generate` returns **HTTP 422** with the same reasons plus stats
when the instance is impossible. Checks include: no rooms / no theory rooms / no lab
rooms, teacher availability vs. demand, teacher weekly and daily limits, section
capacity vs. days × periods, room capacity for section strength, lab periods not
divisible by block size, and lab block longer than the day. Reasons are
`{code, message, entities}` with concrete entity ids.

---

## Solver

**Variables** are session units, not individual periods: a 2-period lab is one variable
with one `(day, start, room)` assignment. Theory periods are single-period variables.
This makes block placement a first-class constraint instead of a repair step.

**Backtracking** (`solver/backtracking.py`):

1. Optional seeded shuffle for reproducibility (`seed=0` is deterministic).
2. Static domains from `TimeGrid` + room compatibility + teacher availability.
3. **MRV** selects the variable with the fewest remaining values; **degree** breaks ties
   by counting constraints on unassigned neighbours.
4. **LCV** orders values by how many neighbour values they eliminate (maintained with
   per-node counters, the optimisation that took the demo from ~4.5 s to ~0.35 s).
5. **Forward checking** removes conflicting `(day, start, room)` tuples from teacher,
   section and `(room, day)` indexes; empty domain triggers backtracking.
6. Deadline + node limit return `{ok:false, reason:{code:...}, stats}` instead of
   hanging. Reasons: `SOLVER_TIMEOUT`, `SOLVER_NODE_LIMIT`, `NO_FEASIBLE_SCHEDULE`.

**Verification**: every solution is re-checked by the independent `check_hard` before it
is returned or persisted. The API stores `hard_violations=0` only after that check.

**Optimizer** (`solver/optimizer.py`): simulated annealing over hard-safe swaps; accepts
equal/worse moves with a temperature schedule, tracks the best hard-feasible solution,
and never saves a regression.

**GA** (`solver/genetic.py`): tournament selection, order crossover, mutation with
greedy repair, elitism. If any hard violation remains after repair, it falls back to
backtracking (`stats.fallback_to_backtracking=true`) so the API contract of zero hard
violations is preserved.

**OR-Tools** (`solver/ortools_solver.py`) is optional. It is commented out of
`requirements.txt` to keep the free Render instance under 512 MB; installing `ortools`
enables `solver="ortools"`.

---

## API

All domain endpoints live under `/api/v1`. Errors share one shape:

```json
{
  "ok": false,
  "reasons": [
    {"code": "TEACHER_CLASH", "message": "Teacher 4 is double-booked …", "entities": [{"teacher_id": 4, "day": 2, "period": 3}]}
  ]
}
```

| Method | Path | Purpose |
| --- | --- | --- |
| GET | `/health` | Liveness + DB connectivity |
| GET/PUT | `/api/v1/time-config` | Days, periods, breaks |
| CRUD | `/api/v1/{departments,teachers,sections,subjects,rooms}` | Reference data |
| CRUD | `/api/v1/teaching-assignments` | Subject × section → teacher |
| CRUD | `/api/v1/teacher-availability` | Unavailable slots |
| CRUD | `/api/v1/teacher-preferences` | Preferred slots + weight |
| GET/PUT | `/api/v1/settings` | Soft weights |
| POST | `/api/v1/validate` | Pre-validation report (200) |
| POST | `/api/v1/timetables/generate` | Sync (201) or background (202) generation |
| GET | `/api/v1/jobs`, `/api/v1/jobs/{id}` | Background job status |
| GET | `/api/v1/timetables` | List timetables |
| GET/DELETE | `/api/v1/timetables/{id}` | Detail / delete (cascades entries) |
| GET | `/api/v1/timetables/{id}/view?mode=section\|teacher\|room&entity_id=` | Grid + conflicts |
| POST | `/api/v1/timetables/{id}/optimize` | Anneal soft score, persist if feasible |
| POST | `/api/v1/timetables/{id}/absence` | Preview/apply absence patch (`dry_run`) |
| GET | `/api/v1/timetables/{id}/absences` | Absence audit |
| GET | `/api/v1/timetables/{id}/export/xlsx` | Excel workbook |
| GET | `/api/v1/timetables/{id}/export/pdf` | Landscape PDF |
| GET | `/api/v1/import/template` | Excel template |
| POST | `/api/v1/import/excel` | Import workbook (upsert) |
| POST | `/api/v1/seed/demo` | Reset + deterministic demo dataset |
| POST | `/api/v1/benchmark` | Synthetic solver comparison |
| POST | `/api/v1/auth/login` | JWT login |
| GET | `/api/v1/auth/me` | Current user |
| CRUD | `/api/v1/auth/users` | Admin-only user management |

### Background generation

`POST /timetables/generate` with `{"run_in_background": true}` creates a `solver_jobs`
row and returns **202** with `{job_id, poll}`. Poll `GET /api/v1/jobs/{id}` for
`pending|running|done|failed`. The job persists the timetable and stores metrics in
`result`; failures store `{reasons:[...]}` in `error`. Use this on Render's free tier for
large instances so the HTTP request never approaches a proxy timeout.

### Absence handler

`POST /timetables/{id}/absence` takes `teacher_id`, `day_from`, `day_to`, `reason`,
`dry_run`. It groups affected entries into session units, locks everything else, and
tries same-department substitutes ordered by qualification and current weekly load. The
response contains a precise diff (`removed`, `added`, `substituted`, `unresolved`),
soft score before/after, and the hard-check result. With `dry_run=false` it applies the
patch atomically only if every affected session is covered and zero hard violations
remain; otherwise it changes nothing.

### Auth

- Roles: `admin`, `hod`, `teacher`; JWT HS256 with configurable expiry.
- Password hashes use PBKDF2-HMAC-SHA256 + per-user salt (stdlib only).
- `REQUIRE_AUTH=false` (default) keeps the demo API open while auth endpoints work.
- Set `REQUIRE_AUTH=true` to protect every `/api/v1/*` route except login/health.
  The middleware allows: admin → everything; HOD → read/write domain data, but no
  seed reset, user administration or deletes; teacher → read-only.
- Department-level scoping for HODs and teacher self-service absence requests are noted
  as future work, not enforced by this prototype.
- `JWT_SECRET` must be strong in production — startup refuses the dev default when
  `ENVIRONMENT=production`.

---

## Frontend

Eight pages, all talking to `/api/v1` through one typed client:

1. **Data entry** — nine tabs of CRUD, Excel import/template, one-click demo seed.
2. **Validation** — pre-validation report, reasons, and dataset shape.
3. **Generate** — solver/seed/timeout/budget, sync or background job polling, soft
   breakdown, recent timetables.
4. **Viewer** — weekly grid by section, teacher or room; conflict banner; Excel/PDF.
5. **Optimizer** — before/after per-constraint chart and improvement stats.
6. **Absence** — date range, preview diff, apply patch, substitute list.
7. **Benchmark** — presets or custom sizes, runtime chart, results table, manual-effort
   estimate.
8. **Login** — JWT sign-in, role explanation, and demo credential hints.

Start with the demo dataset: **Data entry → Load demo dataset**. It creates 2 departments,
20 teachers, 25 subjects, 8 sections, 11 rooms and the matching teaching assignments.

---

## Tests

Pure-solver tests always run without a database. DB/API integration tests skip unless
`TEST_DATABASE_URL` points at a hosted Supabase project.

```powershell
cd backend
..\.venv\Scripts\python.exe -m pytest -q
```

Coverage includes:

- Every hard-constraint code, including lab/break and capacity edge cases.
- Pre-validator reasons for each necessary condition.
- Property test: 12 random feasible instances → solver finishes and the independent
  checker reports zero violations.
- Determinism for a fixed seed, and different output for a different seed.
- Node-limit and timeout paths return reasons quickly instead of hanging.
- Optimizer never breaks hard constraints and never increases soft cost.
- GA produces a hard-feasible timetable.
- API: health, seed, validate, generate → view → optimize → exports, absence dry-run +
  apply, infeasible generation → 422 shape, CRUD conflicts/validation, Excel round-trip,
  benchmark, auth login/roles. These require `TEST_DATABASE_URL`.
- Auth gate (`REQUIRE_AUTH=true`): missing/invalid tokens, public paths, OPTIONS preflight,
  and the full admin/HOD/teacher role matrix (in-memory session double).
- Absence reconstruction: persisted entry rows → solver placements keep session keys,
  block geometry and quotas aligned; missing periods are detected.
- Exports: workbook sheets/cells and a valid landscape PDF from synthetic rows.

Current local result: **61 passed, 9 skipped** (DB tests skipped without a Supabase test
project).

---

## Benchmarks

`scripts/benchmark.py` builds deterministic feasible synthetic instances and compares
solvers on the same input:

```powershell
python scripts/benchmark.py --preset growth --timeout 25 --optimize-budget 0.5
# writes docs/benchmark.csv and docs/benchmark.md
```

Measured on a Windows laptop (Python 3.10), seed 7, 25 s cap, 0.5 s annealing:

| Sections | Solver | Variables | Generation | Nodes | Hard | Soft before → after |
| ---: | :--- | ---: | ---: | ---: | ---: | ---: |
| 4 | backtracking | 44 | 30 ms | 45 | 0 | 28.34 → 0.69 |
| 4 | GA | 44 | 2 139 ms | 80 | 0 | 7.69 → 0.82 |
| 8 | backtracking | 88 | 94 ms | 89 | 0 | 43.62 → 7.09 |
| 8 | GA | 88 | 5 641 ms | 80 | 0 | 23.40 → 4.97 |
| 16 | backtracking | 176 | 327 ms | 177 | 0 | 99.46 → 33.86 |
| 16 | GA | 176 | 17 186 ms | 80 | 0 | 59.82 → 32.32 |
| 24 | backtracking | 264 | 750 ms | 265 | 0 | 151.78 → 79.35 |
| 24 | GA | 264 | 25 077 ms | 54 | 0 | 102.31 → 62.77 |

On the demo dataset (150 session units, 166 required periods), backtracking returns a
hard-feasible timetable in roughly **0.33–0.40 s**; annealing reduces weighted cost from
about **207 → 99** in 3 s with zero violations. The GA needs seconds to tens of seconds
and falls back to backtracking when repair cannot clear a violation.

The endpoint `POST /api/v1/benchmark` exposes the same harness in the UI.

---

## Deployment

### Files

- `render.yaml` — one free Python web service, build installs backend deps and builds the
  SPA; start runs `alembic upgrade head` then Uvicorn.
- `.env.example` — every required variable with safe placeholders.
- `scripts/verify_deployment.py` — post-deploy smoke test.

### Deploy checklist

- [ ] Supabase project created; database password stored in a password manager.
- [ ] Pooler **transaction** URL (6543, `?sslmode=require`) → `DATABASE_URL`.
- [ ] Pooler **session** URL (5432) → `MIGRATION_DATABASE_URL`.
- [ ] `JWT_SECRET` generated (`python -c "import secrets;print(secrets.token_urlsafe(48))"`).
- [ ] `ENVIRONMENT=production`.
- [ ] `DEMO_ADMIN_EMAIL` / `DEMO_ADMIN_PASSWORD` set to non-default values.
- [ ] Repo pushed to GitHub; Render Blueprint points at `render.yaml`.
- [ ] Build succeeds: backend requirements + `npm ci && npm run build`.
- [ ] Start command runs `alembic upgrade head` successfully (look for the revision log).
- [ ] `https://<app>.onrender.com/health` returns `{"status":"ok","database":{"ok":true}}`.
- [ ] `https://<app>.onrender.com/` serves the SPA; deep links like `/viewer` also work.
- [ ] `POST /api/v1/seed/demo` then generate → 201 with `hard_violations: 0`.
- [ ] Excel and PDF downloads open correctly.
- [ ] Run the verifier:

```powershell
$env:DEPLOY_BASE_URL="https://<app>.onrender.com"
python scripts/verify_deployment.py --seed-demo --check-background
```

- [ ] Flip `REQUIRE_AUTH=true` after creating admin users, then sign in from `/login`.
- [ ] Remove or rotate demo credentials; never commit `.env`.

### Supabase notes

- Use the pooler for both app and migrations; the direct host is IPv6-only.
- The app uses a small pool (`pool_size=3`, `max_overflow=2`), `pool_pre_ping=True`,
  `prepare_threshold=None` (required for transaction pooling), and `sslmode=require`.
- The migration engine uses `NullPool` and the session-mode URL.
- Free Render services sleep after inactivity; the first request wakes the service, so
  allow ~30–60 s. Background jobs run in-process and are lost if the instance restarts.

---

## 5-step demo

1. **Load data.** Open the app, go to **Data entry → Load demo dataset** (or
   `POST /api/v1/seed/demo`). Expect 8 sections, 20 teachers, 11 rooms.
2. **Validate.** Open **Validate → Run validation**. Every counting check passes and the
   report shows sessions, required periods, lab blocks and room supply.
3. **Generate.** Open **Generate**, keep backtracking, seed `7`, optimize on, budget 3 s.
   Confirm `hard violations = 0`, inspect the soft breakdown, and open the **Viewer**.
4. **Inspect & export.** In the **Viewer** switch between section, teacher and room;
   verify no conflicts, then download Excel and PDF from the header.
5. **Handle an absence.** Open **Absence**, pick a teacher and next Monday–Friday,
   preview the diff, then apply. The viewer and exports now reflect substitutes with
   zero hard violations. Finish with **Benchmark → Run benchmark** to compare solvers.

API-only equivalent:

```powershell
curl -X POST http://127.0.0.1:8000/api/v1/seed/demo
curl -X POST http://127.0.0.1:8000/api/v1/validate
curl -X POST http://127.0.0.1:8000/api/v1/timetables/generate `
  -H "Content-Type: application/json" `
  -d '{"solver":"backtracking","seed":7,"timeout_s":30,"optimize":true,"optimize_budget_s":3}'
```

---

## Assumptions & limitations

**Assumptions**

- One campus, one time grid (`time_config`), one active timetable per generation run.
- A teaching assignment binds exactly one teacher to a subject × section pair.
- Lab `periods_per_week` is a multiple of `lab_block_size`; a lab block is one variable.
- Room capacity is compared to section strength; department ownership is informational
  unless `strict_room_ownership` is enabled by a caller.
- Working weekdays are `1..days_per_week`; absence dates map to ISO weekdays.
- Soft weights are global, not per department.

**Limitations / deliberate prototype scope**

- No multi-campus, multi-semester or multi-tenant partitioning.
- No real-time collaborative editing; generation is a batch operation.
- Background jobs live in the web process (no Celery/Redis) and do not survive restarts.
- OR-Tools is optional and not installed by default to respect the 512 MB free tier.
- Auth covers API access and roles; row-level security is not mirrored inside Postgres.
- The GA is a comparison baseline, not the primary solver; it may time out and fall back.
- Excel import upserts reference rows by natural keys but does not diff or roll back a
  partially invalid workbook beyond validation errors returned per row.
- Render free instances sleep; the first request after idle is slow by design.
- Timetable deletion cascades entries; there is no version history beyond stored
  snapshots and absence audit rows.

---

## Troubleshooting

| Symptom | Cause / fix |
| --- | --- |
| `DATABASE_URL is not set` | Copy `.env.example` → `.env`, paste the Supabase pooler URL. |
| `direct Supabase host … IPv6-only` | Use the pooler host (`…pooler.supabase.com`), not `db.<ref>.supabase.co`. |
| `SQLite is not supported` | This project intentionally requires hosted Postgres. |
| `prepared statement already exists` | Keep `prepare_threshold=None`; you are on transaction pooling. |
| Generation returns 422 with reasons | Fix the reported supply/demand issue; the payload lists concrete entities. |
| `SOLVER_TIMEOUT` / `SOLVER_NODE_LIMIT` | Raise `timeout_s` / node limit, reduce load, or use background generation. |
| Render build cannot find `npm` | The build command runs `cd frontend` after installing Python deps; ensure the repo root is the service root. |
| SPA deep link 404 | The custom `SPAStaticFiles` fallback serves `index.html`; ensure `frontend/dist/index.html` exists in the image. |
| `401` after enabling auth | Log in at `/login`; the frontend stores the JWT in `localStorage`. |
| Free instance slow after idle | Render sleeps; first request wakes it. |

---

Built as a deployable CSP prototype: deterministic, verifiable, and honest about what
it does not do.
