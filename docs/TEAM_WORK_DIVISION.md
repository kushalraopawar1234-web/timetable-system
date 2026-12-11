# Team Work Division

Four members: **Kushal** (integration lead), **Mithilesh**, **Manoj**, **Manjunath**.

The split is by *module ownership*, not by layer alone. Each module has exactly one owner,
so there is no overlap in files, and every member can explain and defend their part.

## Simple version (for the report)

| Person | Role | Covers |
|---|---|---|
| **Kushal** | Backend + Database + Deployment | database tables, CRUD APIs, login/roles, Excel import, hosting the live site |
| **Mithilesh** | Algorithm (Solver) | timetable logic, hard/soft constraints, pre-validation, benchmark |
| **Manoj** | Backend Features + Testing | timetable generation, optimizer, absence/substitution, background jobs, test cases |
| **Manjunath** | Frontend | all screens, forms, timetable viewer, Excel/PDF export buttons, UI design |

Workflow flow:

```
Data entry  →  Validation  →  Generation  →  Optimizer / Absence  →  Viewer + Export
(Manjunath)    (Mithilesh)     (Manoj)         (Manoj)                (Manjunath)
      └────────────── Kushal: database, APIs, auth, deployment ──────────────┘
```

## 1. Ownership at a glance

| Member | Area | Key deliverables | Owned code (approx.) |
|---|---|---|---|
| **Kushal** | Data platform, auth, deployment | schema + migrations, CRUD API, Excel import, seed, JWT auth, Render + Supabase deployment, verification script | ~3.0k lines |
| **Mithilesh** | Solver core & validation | CSP model, backtracking, hard/soft constraints, pre-validation, benchmark harness | ~2.4k lines |
| **Manoj** | Generation & substitution | generation pipeline, background jobs, optimizer, GA + OR-Tools, absence/substitution, demo dataset | ~3.0k lines |
| **Manjunath** | Frontend & outputs | SPA shell, design system, Data entry / Validate / Viewer / Login pages, Excel + PDF export | ~2.6k lines |

## 2. File-level ownership

### Kushal — data platform, auth, deployment
```
backend/app/config.py, db.py, errors.py, main.py, middleware.py,
            models.py, schemas.py, security.py
backend/app/routers/entities.py, auth.py, seed.py, imports.py,
                     settings.py, health.py
backend/app/services/excel_import.py
backend/alembic/**                      # schema is owned here
scripts/verify_deployment.py
render.yaml, .env.example, README.md
backend/tests/test_api.py, test_auth_gate.py, test_config_and_metadata.py
```
Responsibilities: all 15 tables and foreign keys, Pydantic contracts, role matrix,
demo seeding, Excel import/template, production deployment and smoke verification.
Only Kushal changes the database schema or merges a migration.

### Mithilesh — solver core & validation
```
backend/app/solver/model.py, backtracking.py, hard.py, soft.py, prevalidate.py
backend/app/services/problem_builder.py, benchmark_service.py
backend/app/routers/validate.py, benchmark.py
scripts/benchmark.py
frontend/src/pages/Benchmark.tsx
backend/tests/test_solver.py, test_hard_constraints.py, test_prevalidator.py
```
Responsibilities: problem representation, MRV/LCV/forward-checking search, the full
hard-constraint contract, weighted soft score, necessary-condition pre-checks, and the
backtracking-vs-GA benchmark experiment.

### Manoj — generation & substitution
```
backend/app/services/timetable_ops.py, jobs.py, absence_service.py,
                     demo_data.py, demo_problem.py
backend/app/solver/genetic.py, ortools_solver.py, optimizer.py
backend/app/routers/timetables.py, absence.py
frontend/src/pages/Generate.tsx, Optimizer.tsx, Absence.tsx
backend/tests/test_absence_reconstruction.py
```
Responsibilities: turning a problem into a stored timetable, background job lifecycle,
simulated annealing, GA and OR-Tools adapters, absence preview/apply with minimal
reconstruction, and the demo dataset used by the seeder and benchmark.

### Manjunath — frontend & outputs
```
frontend/src/App.tsx, main.tsx, index.css, api.ts, types.ts, hooks.ts
frontend/src/components/Layout.tsx, ui.tsx
frontend/src/pages/DataEntry.tsx, Validate.tsx, Viewer.tsx, Login.tsx
backend/app/services/exports.py
backend/app/routers/exports.py
backend/tests/test_exports.py
```
Responsibilities: SPA routing and layout, shared UI kit, typed API client, data-entry
screens, viewer grid, sign-in UI, and Excel/PDF generation.

## 3. Shared contracts (do not break without the owner)

| Contract | Owner | Consumers |
|---|---|---|
| Database schema / Alembic revision | Kushal | everyone |
| Pydantic request/response models (`schemas.py`) | Kushal | Mithilesh, Manoj, Manjunath |
| Solver function signatures (`solver/__init__.py` exports) | Mithilesh | Manoj |
| `frontend/src/api.ts` + `types.ts` | Manjunath | Manoj (his three pages), Mithilesh (Benchmark) |
| Deployment env vars and URLs | Kushal | everyone |

Rule: if you need a change in someone else's file, open a PR on their branch or tag them
in review — never edit it directly on `main`.

## 4. Delivery plan

| Phase | Window | Kushal | Mithilesh | Manoj | Manjunath |
|---|---|---|---|---|---|
| 0. Contract freeze (done) | day 0 | schema + OpenAPI frozen | solver interface agreed | job/absence interface agreed | typed client + UI kit agreed |
| 1. Data foundation | week 1 | models, migrations, CRUD, auth, seed | problem model + hard rules | demo dataset | layout, UI kit, Data entry |
| 2. Solver + pipeline | week 2 | Excel import, tests | backtracking, validation | generation, optimizer, jobs | Validate + Viewer pages |
| 3. Features | week 3 | role matrix, smoke tests | benchmark service + page | absence flow + pages | exports, login page |
| 4. Integration | week 4 | deploy, verify 11/11, docs | solver perf notes | demo script, absence demo | UI polish, screenshots |
| 5. Submission | week 4–5 | repo/report merge | algorithm chapter | results chapter | UI chapter + video |

Dependency: **phase 1 must land before phase 2** — the solver and pages both read the
frozen schema and `api.ts`.

## 5. Git workflow

- Branches: `feat/data-platform` (Kushal), `feat/solver` (Mithilesh),
  `feat/generation` (Manoj), `feat/ui` (Manjunath).
- Commit style: `feat(solver): ...`, `fix(api): ...`, `test(...)`, `docs(...)`.
- One PR per feature into `main`; review pairs:
  - Kushal ↔ Mithilesh
  - Manoj ↔ Manjunath
- CI/local gate before PR: `python -m compileall backend/app`,
  `pytest -q` (DB tests need `TEST_DATABASE_URL`), `npm run build` in `frontend/`.
- Daily 15-minute sync: what landed, what is blocked, contract changes.

## 6. Definition of done per module

- Code merged via PR with at least one review.
- Unit/integration tests added or updated; `pytest -q` green.
- Endpoint documented in `/api/docs` (backend) or reachable from the nav (frontend).
- Works on the live deployment (`https://timetable-studio-2jbx.onrender.com`).
- Owner can explain the design and the failure modes without notes.

## 7. Who answers what in the viva

| Question | Answer from |
|---|---|
| Why PostgreSQL, JSONB, pooler, migrations? | Kushal |
| How do auth/roles and the API 404/422 behaviour work? | Kushal |
| How does backtracking with MRV/LCV/FC work? | Mithilesh |
| What are the hard constraints and why can't they be traded? | Mithilesh |
| How are soft weights and the score computed? | Mithilesh |
| How does the absence substitution stay feasible? | Manoj |
| Why background jobs on Render? How does the optimizer work? | Manoj |
| How does the SPA talk to the API? How are exports built? | Manjunath |
| Deployment, demo data, and the 11-check smoke test | Kushal |

## 8. Evidence of contribution

Keep for the report and for evaluation:
- commit history per branch (`git log --author=... --oneline`),
- merged PR links,
- test output (`pytest -q`, `npm run build`),
- screenshots of the module each member owns,
- the module table above, signed off by all four.
