"""
Enrollment Engine
=================

Encodes the business rules that govern whether a member can enroll in a
health plan, and computes the resulting premium. Rules are deliberately
explicit and centralized here (rather than scattered across route handlers)
so they can be audited, unit tested, and tuned independently of the API layer.

Rules implemented:
  1. Member must be Active to submit a new enrollment.
  2. Enrollment window rules:
       - New Hire: must be submitted within NEW_HIRE_WINDOW_DAYS of hire_date,
         and effective_date must be on/after hire_date.
       - Special Enrollment: requires a qualifying_life_event, and must be
         submitted within SPECIAL_ENROLLMENT_WINDOW_DAYS of today.
       - Open Enrollment: must be submitted within the configured annual
         open enrollment window (OPEN_ENROLLMENT_START/END, month/day only,
         evaluated against today's date).
  3. Plan must be active and match the plan year implied by effective_date.
  4. Coverage tier must be consistent with on-file dependents:
       - Employee+Spouse requires >=1 Spouse/Domestic Partner dependent.
       - Employee+Children requires >=1 Child dependent.
       - Family requires both.
  5. Child dependents must be under the ACA dependent age limit (26) as of
     the effective date; dependents nearing the limit trigger a warning
     rather than a hard rejection.
  6. A member cannot hold two Active/Pending enrollments for the same plan
     year at the same time; the existing one must be terminated first.

Premium calculation applies a coverage-tier multiplier to the plan's
employee-only base premium.
"""
from dataclasses import dataclass, field
from datetime import date
from typing import List, Optional

NEW_HIRE_WINDOW_DAYS = 30
SPECIAL_ENROLLMENT_WINDOW_DAYS = 60
DEPENDENT_CHILD_AGE_LIMIT = 26
DEPENDENT_AGE_WARNING_THRESHOLD_MONTHS = 3  # warn if child turns 26 within this many months

# Month/day (inclusive) defining the annual open enrollment window.
OPEN_ENROLLMENT_START = (11, 1)   # November 1
OPEN_ENROLLMENT_END = (12, 15)    # December 15

COVERAGE_TIER_MULTIPLIERS = {
    "Employee Only": 1.0,
    "Employee+Spouse": 2.0,
    "Employee+Children": 1.8,
    "Family": 2.8,
}


class EnrollmentError(Exception):
    """Raised when an enrollment request violates a hard eligibility rule."""
    pass


@dataclass
class MemberInfo:
    hire_date: date
    employment_status: str


@dataclass
class DependentInfo:
    relationship_type: str
    date_of_birth: date


@dataclass
class PlanInfo:
    active: bool
    plan_year: int


@dataclass
class ExistingEnrollment:
    plan_year: int
    status: str  # Pending/Active/Terminated/Cancelled


@dataclass
class EligibilityResult:
    monthly_premium: float
    warnings: List[str] = field(default_factory=list)


def _age_in_years(dob: date, as_of: date) -> int:
    years = as_of.year - dob.year
    if (as_of.month, as_of.day) < (dob.month, dob.day):
        years -= 1
    return years


def _months_until_birthday(dob: date, as_of: date, target_age: int) -> Optional[int]:
    """Months remaining until dob's owner turns target_age, or None if already past."""
    try:
        birthday_at_target_age = dob.replace(year=dob.year + target_age)
    except ValueError:
        # Feb 29 dob edge case
        birthday_at_target_age = dob.replace(year=dob.year + target_age, day=28)
    if birthday_at_target_age <= as_of:
        return None
    return (birthday_at_target_age.year - as_of.year) * 12 + (
        birthday_at_target_age.month - as_of.month
    )


def _in_open_enrollment_window(today: date) -> bool:
    start = (today.month, today.day) >= OPEN_ENROLLMENT_START
    end = (today.month, today.day) <= OPEN_ENROLLMENT_END
    # Window doesn't wrap across New Year in this configuration (Nov 1 - Dec 15).
    return start and end


def validate_and_price_enrollment(
    *,
    member: MemberInfo,
    plan: PlanInfo,
    plan_base_premium: float,
    dependents: List[DependentInfo],
    coverage_tier: str,
    enrollment_type: str,
    qualifying_life_event: Optional[str],
    effective_date: date,
    existing_enrollments: List[ExistingEnrollment],
    today: Optional[date] = None,
) -> EligibilityResult:
    """
    Validates an enrollment request against all business rules. Raises
    EnrollmentError with a human-readable message on the first hard failure.
    Returns an EligibilityResult (premium + soft warnings) on success.
    """
    today = today or date.today()
    warnings: List[str] = []

    # Rule 1: employment status
    if member.employment_status != "Active":
        raise EnrollmentError(
            f"Member employment status is '{member.employment_status}'; only Active "
            "employees may submit new enrollments."
        )

    # Rule 2: enrollment window
    if enrollment_type == "New Hire":
        days_since_hire = (today - member.hire_date).days
        if days_since_hire < 0:
            raise EnrollmentError("Cannot submit a New Hire enrollment before the hire date.")
        if days_since_hire > NEW_HIRE_WINDOW_DAYS:
            raise EnrollmentError(
                f"New Hire enrollment window ({NEW_HIRE_WINDOW_DAYS} days from hire date) "
                f"has expired ({days_since_hire} days have passed)."
            )
        if effective_date < member.hire_date:
            raise EnrollmentError("effective_date cannot be before the member's hire_date.")

    elif enrollment_type == "Special Enrollment":
        if not qualifying_life_event:
            raise EnrollmentError("Special Enrollment requires a qualifying_life_event.")
        # Special enrollment window is measured from today (submission date) as a
        # proxy for the qualifying life event date, since the event date itself
        # isn't separately tracked in this simplified model.
        if (effective_date - today).days > SPECIAL_ENROLLMENT_WINDOW_DAYS:
            raise EnrollmentError(
                f"Special Enrollment effective_date must be within "
                f"{SPECIAL_ENROLLMENT_WINDOW_DAYS} days of submission."
            )

    elif enrollment_type == "Open Enrollment":
        if not _in_open_enrollment_window(today):
            start_m, start_d = OPEN_ENROLLMENT_START
            end_m, end_d = OPEN_ENROLLMENT_END
            raise EnrollmentError(
                f"Open Enrollment submissions are only accepted between "
                f"{start_m}/{start_d} and {end_m}/{end_d} each year."
            )

    # Rule 3: plan must be active and match plan year
    if not plan.active:
        raise EnrollmentError("Selected plan is not active and cannot accept new enrollments.")
    if effective_date.year != plan.plan_year:
        raise EnrollmentError(
            f"effective_date year ({effective_date.year}) must match the plan's "
            f"plan_year ({plan.plan_year})."
        )

    # Rule 4: coverage tier consistency with dependents
    has_spouse = any(d.relationship_type in ("Spouse", "Domestic Partner") for d in dependents)
    has_child = any(d.relationship_type == "Child" for d in dependents)

    if coverage_tier == "Employee+Spouse" and not has_spouse:
        raise EnrollmentError(
            "Coverage tier 'Employee+Spouse' requires at least one Spouse or "
            "Domestic Partner dependent on file."
        )
    if coverage_tier == "Employee+Children" and not has_child:
        raise EnrollmentError(
            "Coverage tier 'Employee+Children' requires at least one Child dependent on file."
        )
    if coverage_tier == "Family" and not (has_spouse and has_child):
        raise EnrollmentError(
            "Coverage tier 'Family' requires at least one Spouse/Domestic Partner AND "
            "at least one Child dependent on file."
        )

    # Rule 5: dependent age eligibility (children only)
    for dep in dependents:
        if dep.relationship_type != "Child":
            continue
        age = _age_in_years(dep.date_of_birth, effective_date)
        if age >= DEPENDENT_CHILD_AGE_LIMIT:
            raise EnrollmentError(
                f"A Child dependent (DOB {dep.date_of_birth.isoformat()}) is age {age}, at or "
                f"above the dependent age limit of {DEPENDENT_CHILD_AGE_LIMIT} as of the "
                "effective date, and is not eligible for coverage."
            )
        months_left = _months_until_birthday(dep.date_of_birth, effective_date, DEPENDENT_CHILD_AGE_LIMIT)
        if months_left is not None and months_left <= DEPENDENT_AGE_WARNING_THRESHOLD_MONTHS:
            warnings.append(
                f"Child dependent (DOB {dep.date_of_birth.isoformat()}) will age out of "
                f"eligibility in {months_left} month(s)."
            )

    # Rule 6: no overlapping active/pending enrollment for the same plan year
    for existing in existing_enrollments:
        if existing.plan_year == plan.plan_year and existing.status in ("Active", "Pending"):
            raise EnrollmentError(
                f"Member already has a {existing.status.lower()} enrollment for plan year "
                f"{plan.plan_year}. Terminate the existing enrollment before adding a new one."
            )

    # Premium calculation
    multiplier = COVERAGE_TIER_MULTIPLIERS.get(coverage_tier)
    if multiplier is None:
        raise EnrollmentError(f"Unknown coverage_tier '{coverage_tier}'.")
    premium = round(plan_base_premium * multiplier, 2)

    return EligibilityResult(monthly_premium=premium, warnings=warnings)
