"""
Pydantic schemas for request validation and response serialization.
"""
from datetime import date, datetime
from typing import Optional, List
from enum import Enum
from pydantic import BaseModel, Field, EmailStr, field_validator, model_validator


class EmploymentStatus(str, Enum):
    active = "Active"
    terminated = "Terminated"
    leave = "Leave"


class RelationshipType(str, Enum):
    spouse = "Spouse"
    child = "Child"
    domestic_partner = "Domestic Partner"


class PlanType(str, Enum):
    hmo = "HMO"
    ppo = "PPO"
    epo = "EPO"
    hdhp = "HDHP"


class MetalTier(str, Enum):
    bronze = "Bronze"
    silver = "Silver"
    gold = "Gold"
    platinum = "Platinum"


class CoverageTier(str, Enum):
    employee_only = "Employee Only"
    employee_spouse = "Employee+Spouse"
    employee_children = "Employee+Children"
    family = "Family"


class EnrollmentType(str, Enum):
    open_enrollment = "Open Enrollment"
    special_enrollment = "Special Enrollment"
    new_hire = "New Hire"


class EnrollmentStatus(str, Enum):
    pending = "Pending"
    active = "Active"
    terminated = "Terminated"
    cancelled = "Cancelled"


# ---------- Member ----------

class MemberBase(BaseModel):
    employee_id: str = Field(..., min_length=1, max_length=30)
    first_name: str = Field(..., min_length=1, max_length=80)
    last_name: str = Field(..., min_length=1, max_length=80)
    email: EmailStr
    date_of_birth: date
    hire_date: date
    employment_status: EmploymentStatus = EmploymentStatus.active

    @field_validator("date_of_birth")
    @classmethod
    def dob_not_future(cls, v: date) -> date:
        if v >= date.today():
            raise ValueError("date_of_birth must be in the past")
        return v


class MemberCreate(MemberBase):
    pass


class MemberOut(MemberBase):
    id: int
    created_at: datetime

    model_config = {"from_attributes": True}


# ---------- Dependent ----------

class DependentBase(BaseModel):
    first_name: str = Field(..., min_length=1, max_length=80)
    last_name: str = Field(..., min_length=1, max_length=80)
    date_of_birth: date
    relationship_type: RelationshipType


class DependentCreate(DependentBase):
    pass


class DependentOut(DependentBase):
    id: int
    member_id: int
    created_at: datetime

    model_config = {"from_attributes": True}


# ---------- Plan ----------

class PlanBase(BaseModel):
    plan_code: str = Field(..., min_length=1, max_length=30)
    name: str = Field(..., min_length=1, max_length=120)
    plan_type: PlanType
    metal_tier: MetalTier
    plan_year: int = Field(..., ge=2020, le=2100)
    monthly_premium_employee_only: float = Field(..., gt=0)
    deductible_individual: float = Field(..., ge=0)
    out_of_pocket_max_individual: float = Field(..., ge=0)
    active: bool = True

    @model_validator(mode="after")
    def oop_at_least_deductible(self):
        if self.out_of_pocket_max_individual < self.deductible_individual:
            raise ValueError("out_of_pocket_max_individual cannot be less than deductible_individual")
        return self


class PlanCreate(PlanBase):
    pass


class PlanOut(PlanBase):
    id: int
    created_at: datetime

    model_config = {"from_attributes": True}


# ---------- Enrollment ----------

class EnrollmentCreate(BaseModel):
    plan_id: int
    coverage_tier: CoverageTier
    enrollment_type: EnrollmentType
    qualifying_life_event: Optional[str] = Field(None, max_length=60)
    effective_date: date

    @model_validator(mode="after")
    def qle_required_for_special_enrollment(self):
        if self.enrollment_type == EnrollmentType.special_enrollment and not self.qualifying_life_event:
            raise ValueError(
                "qualifying_life_event is required when enrollment_type is 'Special Enrollment'"
            )
        return self


class EnrollmentOut(BaseModel):
    id: int
    member_id: int
    plan_id: int
    coverage_tier: str
    enrollment_type: str
    qualifying_life_event: Optional[str]
    effective_date: date
    termination_date: Optional[date]
    status: str
    calculated_monthly_premium: float
    submitted_at: datetime

    model_config = {"from_attributes": True}


class EnrollmentDetail(EnrollmentOut):
    member_name: str
    plan_name: str
    warnings: List[str] = []


class TerminationRequest(BaseModel):
    termination_date: date
