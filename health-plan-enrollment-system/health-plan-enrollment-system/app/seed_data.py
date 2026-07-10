"""
Seeds the database with a sample plan catalog and a few members (with
dependents) so the API and dashboard have something to show out of the box.
Safe to re-run (skips records that already exist).

Usage:
    python -m app.seed_data
"""
from datetime import date

from app.database import SessionLocal, Base, engine
from app import models

Base.metadata.create_all(bind=engine)

PLAN_YEAR = 2026

SAMPLE_PLANS = [
    dict(
        plan_code="HMO-BRONZE-26", name="Bronze HMO Basic", plan_type="HMO", metal_tier="Bronze",
        plan_year=PLAN_YEAR, monthly_premium_employee_only=280.00,
        deductible_individual=6500.00, out_of_pocket_max_individual=9000.00,
    ),
    dict(
        plan_code="PPO-SILVER-26", name="Silver PPO Plus", plan_type="PPO", metal_tier="Silver",
        plan_year=PLAN_YEAR, monthly_premium_employee_only=410.00,
        deductible_individual=3500.00, out_of_pocket_max_individual=7000.00,
    ),
    dict(
        plan_code="PPO-GOLD-26", name="Gold PPO Complete", plan_type="PPO", metal_tier="Gold",
        plan_year=PLAN_YEAR, monthly_premium_employee_only=560.00,
        deductible_individual=1500.00, out_of_pocket_max_individual=5000.00,
    ),
    dict(
        plan_code="HDHP-BRONZE-26", name="HDHP Saver", plan_type="HDHP", metal_tier="Bronze",
        plan_year=PLAN_YEAR, monthly_premium_employee_only=210.00,
        deductible_individual=7000.00, out_of_pocket_max_individual=9500.00,
    ),
]

SAMPLE_MEMBERS = [
    dict(
        employee_id="E10001", first_name="Dana", last_name="Whitfield",
        email="dana.whitfield@example.com", date_of_birth=date(1988, 4, 12),
        hire_date=date(2021, 3, 1), employment_status="Active",
    ),
    dict(
        employee_id="E10002", first_name="Marcus", last_name="Ojo",
        email="marcus.ojo@example.com", date_of_birth=date(1979, 11, 2),
        hire_date=date(2026, 6, 20), employment_status="Active",  # recent new hire
    ),
]

SAMPLE_DEPENDENTS = {
    "E10001": [
        dict(first_name="Alex", last_name="Whitfield", date_of_birth=date(1990, 6, 5), relationship_type="Spouse"),
        dict(first_name="Sam", last_name="Whitfield", date_of_birth=date(2015, 2, 20), relationship_type="Child"),
    ],
}


def run():
    db = SessionLocal()
    try:
        code_to_id = {}
        for p in SAMPLE_PLANS:
            existing = (
                db.query(models.Plan)
                .filter_by(plan_code=p["plan_code"], plan_year=p["plan_year"])
                .first()
            )
            if existing:
                code_to_id[p["plan_code"]] = existing.id
                continue
            plan = models.Plan(**p)
            db.add(plan)
            db.commit()
            db.refresh(plan)
            code_to_id[p["plan_code"]] = plan.id
            print(f"Created plan: {p['name']} ({p['plan_code']})")

        emp_to_id = {}
        for m in SAMPLE_MEMBERS:
            existing = db.query(models.Member).filter_by(employee_id=m["employee_id"]).first()
            if existing:
                emp_to_id[m["employee_id"]] = existing.id
                continue
            member = models.Member(**m)
            db.add(member)
            db.commit()
            db.refresh(member)
            emp_to_id[m["employee_id"]] = member.id
            print(f"Created member: {m['first_name']} {m['last_name']} ({m['employee_id']})")

        for emp_id, deps in SAMPLE_DEPENDENTS.items():
            member_id = emp_to_id[emp_id]
            for d in deps:
                existing = (
                    db.query(models.Dependent)
                    .filter_by(member_id=member_id, first_name=d["first_name"], last_name=d["last_name"])
                    .first()
                )
                if existing:
                    continue
                dependent = models.Dependent(member_id=member_id, **d)
                db.add(dependent)
                db.commit()
                print(f"  Added dependent: {d['first_name']} {d['last_name']} ({d['relationship_type']})")

        print("Seed complete. Plan IDs:", code_to_id, "| Member IDs:", emp_to_id)
    finally:
        db.close()


if __name__ == "__main__":
    run()
