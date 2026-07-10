"""
Endpoints for submitting and managing enrollments. Submission runs every
request through the enrollment engine's eligibility rules and premium
calculation before anything is persisted.
"""
from datetime import date
from typing import List
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.database import get_db
from app import models, schemas
from app.enrollment_engine import (
    validate_and_price_enrollment,
    EnrollmentError,
    MemberInfo,
    DependentInfo,
    PlanInfo,
    ExistingEnrollment,
)

router = APIRouter(tags=["enrollments"])


def _get_member_or_404(db: Session, member_id: int) -> models.Member:
    member = db.get(models.Member, member_id)
    if not member:
        raise HTTPException(status_code=404, detail="Member not found")
    return member


def _get_enrollment_or_404(db: Session, enrollment_id: int) -> models.Enrollment:
    enrollment = db.get(models.Enrollment, enrollment_id)
    if not enrollment:
        raise HTTPException(status_code=404, detail="Enrollment not found")
    return enrollment


@router.post(
    "/api/members/{member_id}/enrollments",
    response_model=schemas.EnrollmentDetail,
    status_code=201,
)
def submit_enrollment(
    member_id: int, payload: schemas.EnrollmentCreate, db: Session = Depends(get_db)
):
    member = _get_member_or_404(db, member_id)

    plan = db.get(models.Plan, payload.plan_id)
    if not plan:
        raise HTTPException(status_code=404, detail="Plan not found")

    dependents = db.query(models.Dependent).filter_by(member_id=member_id).all()
    existing = db.query(models.Enrollment).filter_by(member_id=member_id).all()

    try:
        result = validate_and_price_enrollment(
            member=MemberInfo(
                hire_date=member.hire_date, employment_status=member.employment_status
            ),
            plan=PlanInfo(active=plan.active, plan_year=plan.plan_year),
            plan_base_premium=plan.monthly_premium_employee_only,
            dependents=[
                DependentInfo(relationship_type=d.relationship_type, date_of_birth=d.date_of_birth)
                for d in dependents
            ],
            coverage_tier=payload.coverage_tier.value,
            enrollment_type=payload.enrollment_type.value,
            qualifying_life_event=payload.qualifying_life_event,
            effective_date=payload.effective_date,
            existing_enrollments=[
                ExistingEnrollment(plan_year=e.plan.plan_year, status=e.status) for e in existing
            ],
        )
    except EnrollmentError as e:
        raise HTTPException(status_code=422, detail=str(e))

    enrollment = models.Enrollment(
        member_id=member_id,
        plan_id=payload.plan_id,
        coverage_tier=payload.coverage_tier.value,
        enrollment_type=payload.enrollment_type.value,
        qualifying_life_event=payload.qualifying_life_event,
        effective_date=payload.effective_date,
        status="Pending",
        calculated_monthly_premium=result.monthly_premium,
    )
    db.add(enrollment)
    db.commit()
    db.refresh(enrollment)

    return schemas.EnrollmentDetail(
        **schemas.EnrollmentOut.model_validate(enrollment).model_dump(),
        member_name=f"{member.first_name} {member.last_name}",
        plan_name=plan.name,
        warnings=result.warnings,
    )


@router.get("/api/members/{member_id}/enrollments", response_model=List[schemas.EnrollmentOut])
def list_member_enrollments(member_id: int, db: Session = Depends(get_db)):
    _get_member_or_404(db, member_id)
    return (
        db.query(models.Enrollment)
        .filter_by(member_id=member_id)
        .order_by(models.Enrollment.effective_date.desc())
        .all()
    )


@router.get("/api/enrollments/{enrollment_id}", response_model=schemas.EnrollmentDetail)
def get_enrollment(enrollment_id: int, db: Session = Depends(get_db)):
    enrollment = _get_enrollment_or_404(db, enrollment_id)
    return schemas.EnrollmentDetail(
        **schemas.EnrollmentOut.model_validate(enrollment).model_dump(),
        member_name=f"{enrollment.member.first_name} {enrollment.member.last_name}",
        plan_name=enrollment.plan.name,
        warnings=[],
    )


@router.post("/api/enrollments/{enrollment_id}/activate", response_model=schemas.EnrollmentOut)
def activate_enrollment(enrollment_id: int, db: Session = Depends(get_db)):
    enrollment = _get_enrollment_or_404(db, enrollment_id)
    if enrollment.status != "Pending":
        raise HTTPException(
            status_code=422, detail=f"Only Pending enrollments can be activated (current status: {enrollment.status})"
        )
    enrollment.status = "Active"
    db.commit()
    db.refresh(enrollment)
    return enrollment


@router.post("/api/enrollments/{enrollment_id}/cancel", response_model=schemas.EnrollmentOut)
def cancel_enrollment(enrollment_id: int, db: Session = Depends(get_db)):
    enrollment = _get_enrollment_or_404(db, enrollment_id)
    if enrollment.status != "Pending":
        raise HTTPException(
            status_code=422, detail=f"Only Pending enrollments can be cancelled (current status: {enrollment.status})"
        )
    enrollment.status = "Cancelled"
    db.commit()
    db.refresh(enrollment)
    return enrollment


@router.post("/api/enrollments/{enrollment_id}/terminate", response_model=schemas.EnrollmentOut)
def terminate_enrollment(
    enrollment_id: int, payload: schemas.TerminationRequest, db: Session = Depends(get_db)
):
    enrollment = _get_enrollment_or_404(db, enrollment_id)
    if enrollment.status != "Active":
        raise HTTPException(
            status_code=422, detail=f"Only Active enrollments can be terminated (current status: {enrollment.status})"
        )
    if payload.termination_date < enrollment.effective_date:
        raise HTTPException(
            status_code=422, detail="termination_date cannot be before the enrollment's effective_date"
        )
    enrollment.status = "Terminated"
    enrollment.termination_date = payload.termination_date
    db.commit()
    db.refresh(enrollment)
    return enrollment
