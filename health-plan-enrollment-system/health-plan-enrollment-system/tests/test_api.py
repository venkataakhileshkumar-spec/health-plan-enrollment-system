"""
Integration tests for the FastAPI endpoints, using an isolated in-memory
SQLite database (separate from any dev database file on disk).
"""
import pytest
from datetime import date, timedelta
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.database import Base, get_db
from app.main import app

TEST_DATABASE_URL = "sqlite:///:memory:"

engine = create_engine(
    TEST_DATABASE_URL,
    connect_args={"check_same_thread": False},
    poolclass=StaticPool,
)
TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)


def override_get_db():
    db = TestingSessionLocal()
    try:
        yield db
    finally:
        db.close()


app.dependency_overrides[get_db] = override_get_db


@pytest.fixture(autouse=True)
def setup_db():
    Base.metadata.create_all(bind=engine)
    yield
    Base.metadata.drop_all(bind=engine)


@pytest.fixture
def client():
    return TestClient(app)


SAMPLE_MEMBER = {
    "employee_id": "E9001",
    "first_name": "Jordan",
    "last_name": "Reyes",
    "email": "jordan.reyes@example.com",
    "date_of_birth": "1990-05-15",
    "hire_date": "2020-01-01",
    "employment_status": "Active",
}

SAMPLE_PLAN = {
    "plan_code": "PPO-TEST-26",
    "name": "Test PPO Plan",
    "plan_type": "PPO",
    "metal_tier": "Silver",
    "plan_year": 2026,
    "monthly_premium_employee_only": 400.0,
    "deductible_individual": 2000.0,
    "out_of_pocket_max_individual": 6000.0,
}


def test_health_check(client):
    res = client.get("/api/health")
    assert res.status_code == 200
    assert res.json() == {"status": "ok"}


def test_create_member(client):
    res = client.post("/api/members", json=SAMPLE_MEMBER)
    assert res.status_code == 201
    body = res.json()
    assert body["employee_id"] == "E9001"
    assert "id" in body


def test_create_duplicate_member_returns_409(client):
    client.post("/api/members", json=SAMPLE_MEMBER)
    res = client.post("/api/members", json=SAMPLE_MEMBER)
    assert res.status_code == 409


def test_create_member_future_dob_rejected(client):
    bad = dict(SAMPLE_MEMBER, date_of_birth="2099-01-01")
    res = client.post("/api/members", json=bad)
    assert res.status_code == 422


def test_add_and_list_dependents(client):
    member = client.post("/api/members", json=SAMPLE_MEMBER).json()
    dep_res = client.post(
        f"/api/members/{member['id']}/dependents",
        json={
            "first_name": "Casey",
            "last_name": "Reyes",
            "date_of_birth": "1992-03-01",
            "relationship_type": "Spouse",
        },
    )
    assert dep_res.status_code == 201

    list_res = client.get(f"/api/members/{member['id']}/dependents")
    assert list_res.status_code == 200
    assert len(list_res.json()) == 1


def test_create_plan(client):
    res = client.post("/api/plans", json=SAMPLE_PLAN)
    assert res.status_code == 201
    body = res.json()
    assert body["plan_code"] == "PPO-TEST-26"


def test_create_plan_oop_less_than_deductible_rejected(client):
    bad = dict(SAMPLE_PLAN, deductible_individual=5000.0, out_of_pocket_max_individual=1000.0)
    res = client.post("/api/plans", json=bad)
    assert res.status_code == 422


def test_list_plans_filters_by_year(client):
    client.post("/api/plans", json=SAMPLE_PLAN)
    client.post("/api/plans", json=dict(SAMPLE_PLAN, plan_code="PPO-TEST-25", plan_year=2025))

    res = client.get("/api/plans", params={"plan_year": 2026})
    assert res.status_code == 200
    codes = [p["plan_code"] for p in res.json()]
    assert codes == ["PPO-TEST-26"]


def test_deactivate_plan(client):
    plan = client.post("/api/plans", json=SAMPLE_PLAN).json()
    res = client.patch(f"/api/plans/{plan['id']}/deactivate")
    assert res.status_code == 200
    assert res.json()["active"] is False


def test_submit_enrollment_success(client, monkeypatch):
    member = client.post("/api/members", json=SAMPLE_MEMBER).json()
    plan = client.post("/api/plans", json=SAMPLE_PLAN).json()

    # Force "today" into the open enrollment window via the engine's default
    # (date.today()) is impractical to control here without monkeypatching;
    # instead exercise New Hire path, which only depends on hire_date vs today.
    recent_hire = dict(SAMPLE_MEMBER, employee_id="E9002", hire_date=str(date.today() - timedelta(days=5)))
    member2 = client.post("/api/members", json=recent_hire).json()

    plan_next_year = dict(SAMPLE_PLAN, plan_code="PPO-TEST-CURRENT", plan_year=date.today().year)
    plan2 = client.post("/api/plans", json=plan_next_year).json()

    payload = {
        "plan_id": plan2["id"],
        "coverage_tier": "Employee Only",
        "enrollment_type": "New Hire",
        "qualifying_life_event": None,
        "effective_date": str(date.today()),
    }
    res = client.post(f"/api/members/{member2['id']}/enrollments", json=payload)
    assert res.status_code == 201
    body = res.json()
    assert body["status"] == "Pending"
    assert body["calculated_monthly_premium"] == 400.0
    assert body["plan_name"] == "Test PPO Plan"


def test_submit_enrollment_inactive_member_returns_422(client):
    inactive_member = dict(SAMPLE_MEMBER, employee_id="E9003", employment_status="Terminated")
    member = client.post("/api/members", json=inactive_member).json()
    plan = client.post("/api/plans", json=dict(SAMPLE_PLAN, plan_code="PPO-INACTIVE-TEST", plan_year=date.today().year)).json()

    payload = {
        "plan_id": plan["id"],
        "coverage_tier": "Employee Only",
        "enrollment_type": "New Hire",
        "effective_date": str(date.today()),
    }
    res = client.post(f"/api/members/{member['id']}/enrollments", json=payload)
    assert res.status_code == 422
    assert "employment status" in res.json()["detail"]


def test_submit_enrollment_unknown_plan_returns_404(client):
    member = client.post("/api/members", json=SAMPLE_MEMBER).json()
    payload = {
        "plan_id": 99999,
        "coverage_tier": "Employee Only",
        "enrollment_type": "New Hire",
        "effective_date": str(date.today()),
    }
    res = client.post(f"/api/members/{member['id']}/enrollments", json=payload)
    assert res.status_code == 404


def test_enrollment_lifecycle_activate_and_terminate(client):
    recent_hire = dict(SAMPLE_MEMBER, employee_id="E9004", hire_date=str(date.today() - timedelta(days=2)))
    member = client.post("/api/members", json=recent_hire).json()
    plan = client.post("/api/plans", json=dict(SAMPLE_PLAN, plan_code="PPO-LIFECYCLE", plan_year=date.today().year)).json()

    payload = {
        "plan_id": plan["id"],
        "coverage_tier": "Employee Only",
        "enrollment_type": "New Hire",
        "effective_date": str(date.today()),
    }
    enrollment = client.post(f"/api/members/{member['id']}/enrollments", json=payload).json()
    assert enrollment["status"] == "Pending"

    activate_res = client.post(f"/api/enrollments/{enrollment['id']}/activate")
    assert activate_res.status_code == 200
    assert activate_res.json()["status"] == "Active"

    term_res = client.post(
        f"/api/enrollments/{enrollment['id']}/terminate",
        json={"termination_date": str(date.today() + timedelta(days=30))},
    )
    assert term_res.status_code == 200
    assert term_res.json()["status"] == "Terminated"


def test_cannot_terminate_pending_enrollment(client):
    recent_hire = dict(SAMPLE_MEMBER, employee_id="E9005", hire_date=str(date.today() - timedelta(days=1)))
    member = client.post("/api/members", json=recent_hire).json()
    plan = client.post("/api/plans", json=dict(SAMPLE_PLAN, plan_code="PPO-PENDINGTERM", plan_year=date.today().year)).json()

    payload = {
        "plan_id": plan["id"],
        "coverage_tier": "Employee Only",
        "enrollment_type": "New Hire",
        "effective_date": str(date.today()),
    }
    enrollment = client.post(f"/api/members/{member['id']}/enrollments", json=payload).json()

    res = client.post(
        f"/api/enrollments/{enrollment['id']}/terminate",
        json={"termination_date": str(date.today() + timedelta(days=10))},
    )
    assert res.status_code == 422


def test_cancel_pending_enrollment(client):
    recent_hire = dict(SAMPLE_MEMBER, employee_id="E9006", hire_date=str(date.today() - timedelta(days=1)))
    member = client.post("/api/members", json=recent_hire).json()
    plan = client.post("/api/plans", json=dict(SAMPLE_PLAN, plan_code="PPO-CANCEL", plan_year=date.today().year)).json()

    payload = {
        "plan_id": plan["id"],
        "coverage_tier": "Employee Only",
        "enrollment_type": "New Hire",
        "effective_date": str(date.today()),
    }
    enrollment = client.post(f"/api/members/{member['id']}/enrollments", json=payload).json()

    res = client.post(f"/api/enrollments/{enrollment['id']}/cancel")
    assert res.status_code == 200
    assert res.json()["status"] == "Cancelled"
