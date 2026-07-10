"""
ORM models for members, their dependents, the plan catalog, and enrollments.
"""
from datetime import datetime, date
from sqlalchemy import (
    Column, Integer, String, Float, Date, DateTime, ForeignKey, Boolean, UniqueConstraint
)
from sqlalchemy.orm import relationship

from app.database import Base


class Member(Base):
    __tablename__ = "members"

    id = Column(Integer, primary_key=True, index=True)
    employee_id = Column(String(30), nullable=False, unique=True, index=True)
    first_name = Column(String(80), nullable=False)
    last_name = Column(String(80), nullable=False)
    email = Column(String(255), nullable=False)
    date_of_birth = Column(Date, nullable=False)
    hire_date = Column(Date, nullable=False)
    employment_status = Column(String(20), nullable=False, default="Active")  # Active/Terminated/Leave
    created_at = Column(DateTime, default=datetime.utcnow)

    dependents = relationship("Dependent", back_populates="member", cascade="all, delete-orphan")
    enrollments = relationship("Enrollment", back_populates="member", cascade="all, delete-orphan")


class Dependent(Base):
    __tablename__ = "dependents"

    id = Column(Integer, primary_key=True, index=True)
    member_id = Column(Integer, ForeignKey("members.id"), nullable=False)
    first_name = Column(String(80), nullable=False)
    last_name = Column(String(80), nullable=False)
    date_of_birth = Column(Date, nullable=False)
    relationship_type = Column(String(20), nullable=False)  # Spouse/Child/Domestic Partner
    created_at = Column(DateTime, default=datetime.utcnow)

    member = relationship("Member", back_populates="dependents")


class Plan(Base):
    __tablename__ = "plans"

    id = Column(Integer, primary_key=True, index=True)
    plan_code = Column(String(30), nullable=False, unique=True, index=True)
    name = Column(String(120), nullable=False)
    plan_type = Column(String(10), nullable=False)  # HMO/PPO/EPO/HDHP
    metal_tier = Column(String(10), nullable=False)  # Bronze/Silver/Gold/Platinum
    plan_year = Column(Integer, nullable=False)
    monthly_premium_employee_only = Column(Float, nullable=False)
    deductible_individual = Column(Float, nullable=False)
    out_of_pocket_max_individual = Column(Float, nullable=False)
    active = Column(Boolean, nullable=False, default=True)
    created_at = Column(DateTime, default=datetime.utcnow)

    enrollments = relationship("Enrollment", back_populates="plan")

    __table_args__ = (UniqueConstraint("plan_code", "plan_year", name="uq_plan_code_year"),)


class Enrollment(Base):
    __tablename__ = "enrollments"

    id = Column(Integer, primary_key=True, index=True)
    member_id = Column(Integer, ForeignKey("members.id"), nullable=False)
    plan_id = Column(Integer, ForeignKey("plans.id"), nullable=False)

    coverage_tier = Column(String(30), nullable=False)  # Employee Only/Employee+Spouse/Employee+Children/Family
    enrollment_type = Column(String(20), nullable=False)  # Open Enrollment/Special Enrollment/New Hire
    qualifying_life_event = Column(String(60), nullable=True)  # required if enrollment_type == Special Enrollment

    effective_date = Column(Date, nullable=False)
    termination_date = Column(Date, nullable=True)
    status = Column(String(20), nullable=False, default="Pending")  # Pending/Active/Terminated/Cancelled

    calculated_monthly_premium = Column(Float, nullable=False)

    submitted_at = Column(DateTime, default=datetime.utcnow)

    member = relationship("Member", back_populates="enrollments")
    plan = relationship("Plan", back_populates="enrollments")
