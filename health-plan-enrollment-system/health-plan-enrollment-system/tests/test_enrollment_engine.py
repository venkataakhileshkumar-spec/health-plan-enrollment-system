"""
Unit tests for the enrollment engine's eligibility rules and premium
calculation. These pin down business-rule behavior independent of the API.
"""
import pytest
from datetime import date

from app.enrollment_engine import (
    validate_and_price_enrollment,
    EnrollmentError,
    MemberInfo,
    DependentInfo,
    PlanInfo,
    ExistingEnrollment,
    _in_open_enrollment_window,
)

# Open Enrollment for plan year 2026 happens Nov 1 - Dec 15, 2025.
PLAN_YEAR = 2026
TODAY = date(2025, 11, 15)  # inside the open enrollment window (month/day based)


def base_kwargs(**overrides):
    kwargs = dict(
        member=MemberInfo(hire_date=date(2020, 1, 1), employment_status="Active"),
        plan=PlanInfo(active=True, plan_year=PLAN_YEAR),
        plan_base_premium=400.0,
        dependents=[],
        coverage_tier="Employee Only",
        enrollment_type="Open Enrollment",
        qualifying_life_event=None,
        effective_date=date(2026, 1, 1),
        existing_enrollments=[],
        today=TODAY,
    )
    kwargs.update(overrides)
    return kwargs


def test_open_enrollment_window_detection():
    assert _in_open_enrollment_window(date(2026, 11, 1)) is True
    assert _in_open_enrollment_window(date(2026, 12, 15)) is True
    assert _in_open_enrollment_window(date(2026, 10, 31)) is False
    assert _in_open_enrollment_window(date(2026, 12, 16)) is False


def test_successful_employee_only_enrollment():
    result = validate_and_price_enrollment(**base_kwargs())
    assert result.monthly_premium == 400.0
    assert result.warnings == []


def test_inactive_member_rejected():
    with pytest.raises(EnrollmentError, match="employment status"):
        validate_and_price_enrollment(
            **base_kwargs(member=MemberInfo(hire_date=date(2020, 1, 1), employment_status="Terminated"))
        )


def test_open_enrollment_outside_window_rejected():
    with pytest.raises(EnrollmentError, match="Open Enrollment"):
        validate_and_price_enrollment(**base_kwargs(today=date(2025, 6, 1)))


def test_new_hire_within_window_accepted():
    result = validate_and_price_enrollment(
        **base_kwargs(
            member=MemberInfo(hire_date=date(2025, 11, 1), employment_status="Active"),
            enrollment_type="New Hire",
            effective_date=date(2025, 11, 20),
            plan=PlanInfo(active=True, plan_year=2025),
            today=date(2025, 11, 20),
        )
    )
    assert result.monthly_premium == 400.0


def test_new_hire_outside_window_rejected():
    with pytest.raises(EnrollmentError, match="New Hire enrollment window"):
        validate_and_price_enrollment(
            **base_kwargs(
                member=MemberInfo(hire_date=date(2025, 1, 1), employment_status="Active"),
                enrollment_type="New Hire",
                effective_date=date(2025, 11, 20),
                plan=PlanInfo(active=True, plan_year=2025),
                today=date(2025, 11, 20),
            )
        )


def test_new_hire_effective_before_hire_date_rejected():
    with pytest.raises(EnrollmentError, match="cannot be before"):
        validate_and_price_enrollment(
            **base_kwargs(
                member=MemberInfo(hire_date=date(2025, 11, 10), employment_status="Active"),
                enrollment_type="New Hire",
                effective_date=date(2025, 11, 1),
                plan=PlanInfo(active=True, plan_year=2025),
                today=date(2025, 11, 15),
            )
        )


def test_special_enrollment_requires_qle():
    with pytest.raises(EnrollmentError, match="qualifying_life_event"):
        validate_and_price_enrollment(
            **base_kwargs(
                enrollment_type="Special Enrollment",
                qualifying_life_event=None,
                effective_date=date(2025, 12, 1),
                plan=PlanInfo(active=True, plan_year=2025),
                today=date(2025, 11, 15),
            )
        )


def test_special_enrollment_outside_window_rejected():
    with pytest.raises(EnrollmentError, match="Special Enrollment effective_date"):
        validate_and_price_enrollment(
            **base_kwargs(
                enrollment_type="Special Enrollment",
                qualifying_life_event="Marriage",
                effective_date=date(2026, 6, 1),
                today=date(2025, 11, 15),
            )
        )


def test_plan_inactive_rejected():
    with pytest.raises(EnrollmentError, match="not active"):
        validate_and_price_enrollment(
            **base_kwargs(plan=PlanInfo(active=False, plan_year=PLAN_YEAR))
        )


def test_effective_date_year_mismatch_rejected():
    with pytest.raises(EnrollmentError, match="plan_year"):
        validate_and_price_enrollment(
            **base_kwargs(effective_date=date(2028, 1, 1))
        )


def test_employee_spouse_requires_spouse_dependent():
    with pytest.raises(EnrollmentError, match="Employee\\+Spouse"):
        validate_and_price_enrollment(
            **base_kwargs(coverage_tier="Employee+Spouse", dependents=[])
        )


def test_employee_spouse_with_spouse_dependent_succeeds():
    result = validate_and_price_enrollment(
        **base_kwargs(
            coverage_tier="Employee+Spouse",
            dependents=[DependentInfo(relationship_type="Spouse", date_of_birth=date(1985, 1, 1))],
        )
    )
    assert result.monthly_premium == 800.0  # 400 * 2.0 multiplier


def test_family_requires_both_spouse_and_child():
    with pytest.raises(EnrollmentError, match="Family"):
        validate_and_price_enrollment(
            **base_kwargs(
                coverage_tier="Family",
                dependents=[DependentInfo(relationship_type="Spouse", date_of_birth=date(1985, 1, 1))],
            )
        )


def test_family_with_spouse_and_child_succeeds():
    result = validate_and_price_enrollment(
        **base_kwargs(
            coverage_tier="Family",
            dependents=[
                DependentInfo(relationship_type="Spouse", date_of_birth=date(1985, 1, 1)),
                DependentInfo(relationship_type="Child", date_of_birth=date(2015, 1, 1)),
            ],
        )
    )
    assert result.monthly_premium == 1120.0  # 400 * 2.8


def test_child_over_age_limit_rejected():
    with pytest.raises(EnrollmentError, match="age limit"):
        validate_and_price_enrollment(
            **base_kwargs(
                coverage_tier="Employee+Children",
                dependents=[DependentInfo(relationship_type="Child", date_of_birth=date(1998, 1, 1))],
            )
        )


def test_child_nearing_age_limit_produces_warning():
    # Child born 2000-02-01 turns 26 on 2026-02-01; effective date 2026-01-01
    # is 1 month before that birthday => warning, not rejection.
    result = validate_and_price_enrollment(
        **base_kwargs(
            coverage_tier="Employee+Children",
            dependents=[DependentInfo(relationship_type="Child", date_of_birth=date(2000, 2, 1))],
        )
    )
    assert len(result.warnings) == 1
    assert "age out" in result.warnings[0]


def test_overlapping_active_enrollment_same_plan_year_rejected():
    with pytest.raises(EnrollmentError, match="already has"):
        validate_and_price_enrollment(
            **base_kwargs(
                existing_enrollments=[ExistingEnrollment(plan_year=PLAN_YEAR, status="Active")]
            )
        )


def test_overlapping_terminated_enrollment_allowed():
    result = validate_and_price_enrollment(
        **base_kwargs(
            existing_enrollments=[ExistingEnrollment(plan_year=PLAN_YEAR, status="Terminated")]
        )
    )
    assert result.monthly_premium == 400.0


def test_different_plan_year_enrollment_allowed_even_if_existing_active():
    result = validate_and_price_enrollment(
        **base_kwargs(
            existing_enrollments=[ExistingEnrollment(plan_year=2025, status="Active")]
        )
    )
    assert result.monthly_premium == 400.0
