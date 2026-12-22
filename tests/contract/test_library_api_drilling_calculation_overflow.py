"""Contract test: CALCULATION_OVERFLOW guard for extreme-but-individually
-valid drilling inputs.

``target_rpm`` and ``diameter`` deliberately have no practical lower (or, for
``target_rpm``, upper) bound beyond positivity and finiteness — but an
extreme value can make a downstream product over- or underflow. Rather than
surface a result with inf/nan/zero fields, or raise ``ZeroDivisionError`` /
``OverflowError``, this must be reported as a structured
``CALCULATION_OVERFLOW`` error (FR-012/FR-015 never-raises contract) for
STANDARD and FIXED_RPM modes, mirroring milling's and turning's identical
guards (POWER_CONSTRAINED reports ``INFEASIBLE_POWER_BUDGET``, covered by
tests/contract/test_library_api_power_constrained_errors.py). Issue #55.
"""

from mfgparams import CalculationMode, calculate

_DRILLING_ARGS = dict(
    diameter=10,
    depth=25,
    material="Mild Steel",
    tool="Carbide",
)


def test_subnormal_target_rpm_fixed_rpm_reports_overflow_not_crash():
    """FIXED_RPM's target_rpm has no lower bound beyond positivity — a
    positive-subnormal value (e.g. 5e-324) underflows feed_rate_mm_min to
    exactly 0.0, which previously raised ZeroDivisionError when computing
    machining_time_min. Must instead surface as a structured
    CALCULATION_OVERFLOW result (FR-012/FR-015 never-raises contract)."""
    result = calculate(
        **_DRILLING_ARGS,
        mode=CalculationMode.FIXED_RPM,
        target_rpm=5e-324,
    )
    assert result.error is not None
    assert result.error.code == "CALCULATION_OVERFLOW"
    assert result.spindle_speed_rpm is None
    assert result.feed_rate is None
    assert result.machining_time is None
    assert result.torque is None
    assert result.power_required is None
    assert result.mode is CalculationMode.FIXED_RPM


def test_extreme_large_target_rpm_fixed_rpm_reports_overflow():
    """An extreme but finite target_rpm overflows power_required to inf;
    must be rejected rather than returned as a result with an inf field."""
    result = calculate(
        **_DRILLING_ARGS,
        mode=CalculationMode.FIXED_RPM,
        target_rpm=1e308,
    )
    assert result.error is not None
    assert result.error.code == "CALCULATION_OVERFLOW"
    assert result.spindle_speed_rpm is None


def test_arbitrary_precision_int_target_rpm_fixed_rpm_reports_overflow():
    """An int too large to convert to a C double (e.g. 10**1000) passes
    validate_target_rpm() because Python ints are always finite; must be
    reported as CALCULATION_OVERFLOW, never an OverflowError."""
    result = calculate(
        **_DRILLING_ARGS,
        mode=CalculationMode.FIXED_RPM,
        target_rpm=10**1000,
    )
    assert result.error is not None
    assert result.error.code == "CALCULATION_OVERFLOW"
    assert result.spindle_speed_rpm is None


def test_subnormal_diameter_standard_mode_reports_overflow_not_zero_result():
    """A positive-subnormal diameter (5e-324) passes validation, then
    underflows torque_nm and power_kw to exactly 0.0 while every field
    stays finite — a spuriously "successful" zero-power result. Must
    instead surface as a structured CALCULATION_OVERFLOW result
    (_reject_if_invalid() requires every field to be finite AND strictly
    positive)."""
    result = calculate(
        **{**_DRILLING_ARGS, "diameter": 5e-324},
        mode=CalculationMode.STANDARD,
    )
    assert result.error is not None
    assert result.error.code == "CALCULATION_OVERFLOW"
    assert result.spindle_speed_rpm is None
    assert result.torque is None
    assert result.power_required is None


def test_normal_fixed_rpm_does_not_overflow():
    """Sanity check: an ordinary, realistic target_rpm is unaffected."""
    result = calculate(
        **_DRILLING_ARGS,
        mode=CalculationMode.FIXED_RPM,
        target_rpm=1200,
    )
    assert result.error is None
    assert result.spindle_speed_rpm == 1200
    assert result.feed_rate is not None
    assert result.machining_time is not None
    assert result.power_required is not None


def test_normal_standard_mode_does_not_overflow():
    """Sanity check: ordinary drilling parameters are unaffected."""
    result = calculate(**_DRILLING_ARGS, mode=CalculationMode.STANDARD)
    assert result.error is None
    assert result.spindle_speed_rpm is not None
    assert result.power_required is not None


def test_subnormal_available_power_power_constrained_is_infeasible_not_crash():
    """A positive-subnormal available_power (e.g. 5e-324) can make the
    adjusted spindle speed underflow, or leave a downstream division
    overflowing to inf — must still surface as a structured
    INFEASIBLE_POWER_BUDGET result, never a ZeroDivisionError crash."""
    result = calculate(
        **_DRILLING_ARGS,
        mode=CalculationMode.POWER_CONSTRAINED,
        available_power=5e-324,
    )
    assert result.error is not None
    assert result.error.code == "INFEASIBLE_POWER_BUDGET"
    assert result.spindle_speed_rpm is None
