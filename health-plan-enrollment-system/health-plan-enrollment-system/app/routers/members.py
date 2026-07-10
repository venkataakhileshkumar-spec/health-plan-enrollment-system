"""
CRUD endpoints for members and their dependents.
"""
from typing import List, Optional
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session
from sqlalchemy.exc import IntegrityError

from app.database import get_db
from app import models, schemas

router = APIRouter(prefix="/api/members", tags=["members"])


def _get_member_or_404(db: Session, member_id: int) -> models.Member:
    member = db.get(models.Member, member_id)
    if not member:
        raise HTTPException(status_code=404, detail="Member not found")
    return member


@router.post("", response_model=schemas.MemberOut, status_code=201)
def create_member(payload: schemas.MemberCreate, db: Session = Depends(get_db)):
    member = models.Member(**payload.model_dump())
    db.add(member)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(
            status_code=409, detail=f"Member with employee_id '{payload.employee_id}' already exists."
        )
    db.refresh(member)
    return member


@router.get("", response_model=List[schemas.MemberOut])
def list_members(
    employment_status: Optional[schemas.EmploymentStatus] = Query(None),
    db: Session = Depends(get_db),
):
    query = db.query(models.Member)
    if employment_status:
        query = query.filter(models.Member.employment_status == employment_status.value)
    return query.order_by(models.Member.last_name, models.Member.first_name).all()


@router.get("/{member_id}", response_model=schemas.MemberOut)
def get_member(member_id: int, db: Session = Depends(get_db)):
    return _get_member_or_404(db, member_id)


@router.delete("/{member_id}", status_code=204)
def delete_member(member_id: int, db: Session = Depends(get_db)):
    member = _get_member_or_404(db, member_id)
    db.delete(member)
    db.commit()
    return None


@router.post("/{member_id}/dependents", response_model=schemas.DependentOut, status_code=201)
def add_dependent(member_id: int, payload: schemas.DependentCreate, db: Session = Depends(get_db)):
    _get_member_or_404(db, member_id)
    dependent = models.Dependent(member_id=member_id, **payload.model_dump())
    db.add(dependent)
    db.commit()
    db.refresh(dependent)
    return dependent


@router.get("/{member_id}/dependents", response_model=List[schemas.DependentOut])
def list_dependents(member_id: int, db: Session = Depends(get_db)):
    _get_member_or_404(db, member_id)
    return db.query(models.Dependent).filter_by(member_id=member_id).all()


@router.delete("/{member_id}/dependents/{dependent_id}", status_code=204)
def delete_dependent(member_id: int, dependent_id: int, db: Session = Depends(get_db)):
    _get_member_or_404(db, member_id)
    dependent = db.get(models.Dependent, dependent_id)
    if not dependent or dependent.member_id != member_id:
        raise HTTPException(status_code=404, detail="Dependent not found")
    db.delete(dependent)
    db.commit()
    return None
