"""
CRUD endpoints for the plan catalog.
"""
from typing import List, Optional
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session
from sqlalchemy.exc import IntegrityError

from app.database import get_db
from app import models, schemas

router = APIRouter(prefix="/api/plans", tags=["plans"])


@router.post("", response_model=schemas.PlanOut, status_code=201)
def create_plan(payload: schemas.PlanCreate, db: Session = Depends(get_db)):
    data = payload.model_dump()
    data["plan_type"] = data["plan_type"].value if hasattr(data["plan_type"], "value") else data["plan_type"]
    data["metal_tier"] = data["metal_tier"].value if hasattr(data["metal_tier"], "value") else data["metal_tier"]
    plan = models.Plan(**data)
    db.add(plan)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(
            status_code=409,
            detail=f"Plan '{payload.plan_code}' for plan year {payload.plan_year} already exists.",
        )
    db.refresh(plan)
    return plan


@router.get("", response_model=List[schemas.PlanOut])
def list_plans(
    plan_year: Optional[int] = Query(None),
    active_only: bool = Query(True),
    db: Session = Depends(get_db),
):
    query = db.query(models.Plan)
    if plan_year:
        query = query.filter(models.Plan.plan_year == plan_year)
    if active_only:
        query = query.filter(models.Plan.active.is_(True))
    return query.order_by(models.Plan.plan_year.desc(), models.Plan.name).all()


@router.get("/{plan_id}", response_model=schemas.PlanOut)
def get_plan(plan_id: int, db: Session = Depends(get_db)):
    plan = db.get(models.Plan, plan_id)
    if not plan:
        raise HTTPException(status_code=404, detail="Plan not found")
    return plan


@router.patch("/{plan_id}/deactivate", response_model=schemas.PlanOut)
def deactivate_plan(plan_id: int, db: Session = Depends(get_db)):
    plan = db.get(models.Plan, plan_id)
    if not plan:
        raise HTTPException(status_code=404, detail="Plan not found")
    plan.active = False
    db.commit()
    db.refresh(plan)
    return plan
