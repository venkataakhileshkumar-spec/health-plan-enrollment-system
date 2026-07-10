# Health Plan Enrollment System

A benefits-administration service that manages members, their dependents,
a health plan catalog, and enrollments — enforcing real-world enrollment
eligibility rules (enrollment windows, dependent eligibility, coverage tier
consistency) and computing premiums transparently.

Built with **FastAPI + SQLAlchemy**, a rules-based **enrollment engine**,
and a lightweight built-in dashboard (no frontend build step required).

---

## Enrollment rules enforced

The engine (`app/enrollment_engine.py`) centralizes every eligibility rule so
they can be audited and unit tested independently of the API layer:

1. **Employment status** — only Active members may submit new enrollments.
2. **Enrollment windows**:
   - **New Hire** — must be submitted within 30 days of hire date; effective date can't precede the hire date.
   - **Special Enrollment** — requires a qualifying life event, and effective date must be within 60 days of submission.
   - **Open Enrollment** — only accepted Nov 1 – Dec 15 each year (configurable).
3. **Plan validity** — plan must be active, and its `plan_year` must match the enrollment's effective-date year.
4. **Coverage tier consistency** — `Employee+Spouse` requires a Spouse/Domestic Partner dependent on file; `Employee+Children` requires a Child dependent; `Family` requires both.
5. **Dependent age eligibility** — Child dependents must be under 26 as of the effective date (ACA standard); dependents nearing that limit produce a warning rather than a rejection.
6. **No duplicate coverage** — a member can't hold two Active/Pending enrollments for the same plan year without terminating the existing one first.

Premiums are calculated as `plan.monthly_premium_employee_only × coverage_tier_multiplier`:

| Coverage Tier | Multiplier |
|---|---|
| Employee Only | 1.0 |
| Employee+Spouse | 2.0 |
| Employee+Children | 1.8 |
| Family | 2.8 |

## Project structure

```
health-plan-enrollment-system/
├── app/
│   ├── main.py                # FastAPI app + router wiring
│   ├── database.py            # SQLAlchemy engine/session
│   ├── models.py               # ORM models (Member, Dependent, Plan, Enrollment)
│   ├── schemas.py               # Pydantic request/response models
│   ├── enrollment_engine.py   # Eligibility rules + premium calculation
│   ├── seed_data.py            # Sample data loader
│   └── routers/
│       ├── members.py         # Member + dependent CRUD
│       ├── plans.py           # Plan catalog CRUD
│       └── enrollments.py     # Submission + lifecycle (activate/cancel/terminate)
├── frontend/
│   └── index.html              # Dashboard (vanilla JS)
├── tests/
│   ├── test_enrollment_engine.py  # Unit tests for eligibility rules
│   └── test_api.py                # API integration tests (in-memory DB)
├── Dockerfile
├── docker-compose.yml
├── requirements.txt
└── .env.example
```

## Quick start (local)

```bash
python -m venv venv
source venv/bin/activate      # Windows: venv\Scripts\activate
pip install -r requirements.txt

# optional: load sample plans, members, and dependents
python -m app.seed_data

uvicorn app.main:app --reload
```

Open **http://localhost:8000** for the dashboard, or
**http://localhost:8000/docs** for interactive API docs (Swagger UI).

## Quick start (Docker)

```bash
docker compose up --build
```

Data persists in a named Docker volume (`enrollment_data`) so it survives
container restarts.

## Running tests

```bash
pytest -v
```

## API overview

| Method | Path | Description |
|---|---|---|
| POST | `/api/members` | Create a member |
| GET | `/api/members` | List members (optional `?employment_status=Active`) |
| GET | `/api/members/{id}` | Get one member |
| DELETE | `/api/members/{id}` | Delete a member |
| POST | `/api/members/{id}/dependents` | Add a dependent |
| GET | `/api/members/{id}/dependents` | List a member's dependents |
| DELETE | `/api/members/{id}/dependents/{dep_id}` | Remove a dependent |
| POST | `/api/plans` | Create a plan |
| GET | `/api/plans` | List plans (optional `?plan_year=2026&active_only=true`) |
| GET | `/api/plans/{id}` | Get one plan |
| PATCH | `/api/plans/{id}/deactivate` | Deactivate a plan |
| POST | `/api/members/{id}/enrollments` | Submit an enrollment (runs eligibility rules) |
| GET | `/api/members/{id}/enrollments` | List a member's enrollment history |
| GET | `/api/enrollments/{id}` | Get enrollment detail |
| POST | `/api/enrollments/{id}/activate` | Move Pending → Active |
| POST | `/api/enrollments/{id}/cancel` | Cancel a Pending enrollment |
| POST | `/api/enrollments/{id}/terminate` | Terminate an Active enrollment |
| GET | `/api/health` | Liveness check |

### Example: submit an enrollment

```bash
curl -X POST http://localhost:8000/api/members/1/enrollments \
  -H "Content-Type: application/json" \
  -d '{
    "plan_id": 2,
    "coverage_tier": "Family",
    "enrollment_type": "Open Enrollment",
    "effective_date": "2027-01-01"
  }'
```

If a rule fails, the API returns `422` with a message explaining exactly
which rule was violated (e.g. missing dependent for the requested coverage
tier, enrollment window expired, etc.).

## Configuration

| Variable | Default | Description |
|---|---|---|
| `DATABASE_URL` | `sqlite:///./enrollment.db` | Any SQLAlchemy-compatible DSN (swap in Postgres/MySQL for production) |

## Notes on extending this project

- **Swap the database**: change `DATABASE_URL` to a Postgres/MySQL DSN — no code changes needed.
- **Tune the rules**: adjust window lengths, age limits, and coverage-tier multipliers as constants in `enrollment_engine.py`.
- **Add auth**: none is included by default; put this behind an API gateway or add OAuth2/JWT middleware before exposing publicly, especially since this stores identifiable member and dependent PII.
- **Qualifying life event tracking**: the current model measures the Special Enrollment window from submission date as a simplification — a production system would track the actual QLE date separately.
