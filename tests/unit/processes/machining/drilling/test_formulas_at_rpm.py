"""Unit tests for calculate_drilling_metrics_at_rpm() and the power-scaling
helper (T008).

Covers: nominal-equals-standard case, boundary case where available power
exactly equals nominal power (asserting the no-reduction/no-op path per
FR-003, using math.isclose(rel_tol=1e-9)), reduced-RPM case, and
zero/negative available power.
"""

import math

from mfgparams.processes.machining.drilling.formulas import (
    calculate_drilling_metrics,
    calculate_drilling_metrics_at_rpm,
    calculate_power_constrained_metrics,
)
from mfgparams.processes.machining.drilling.tools import get_tool
from mfgparams.registry import get_material


def test_at_rpm_matches_standard_when_given_the_nominal_rpm():
    material = get_material("Mild Steel")
    tool = get_tool("Carbide")

    nominal = calculate_drilling_metrics(10, 25, material, tool)
    at_rpm = calculate_drilling_metrics_at_rpm(10, 25, material, tool, nominal.spindle_speed_rpm)

    assert math.isclose(at_rpm.feed_rate_mm_min, nominal.feed_rate_mm_min, rel_tol=1e-9)
    assert math.isclose(at_rpm.machining_time_min, nominal.machining_time_min, rel_tol=1e-9)
    assert math.isclose(at_rpm.torque_nm, nominal.torque_nm, rel_tol=1e-9)
    assert math.isclose(at_rpm.power_kw, nominal.power_kw, rel_tol=1e-9)


def test_at_rpm_torque_independent_of_spindle_speed():
    material = get_material("Mild Steel")
    tool = get_tool("Carbide")

    low = calculate_drilling_metrics_at_rpm(10, 25, material, tool, 100)
    high = calculate_drilling_metrics_at_rpm(10, 25, material, tool, 5000)

    # Torque depends only on diameter/material/tool, not spindle speed
    # (research.md #1).
    assert math.isclose(low.torque_nm, high.torque_nm, rel_tol=1e-9)


def test_power_constrained_reduces_spindle_speed_when_budget_below_nominal():
    material = get_material("Mild Steel")
    tool = get_tool("Carbide")

    nominal = calculate_drilling_metrics(10, 25, material, tool)
    budget_kw = nominal.power_kw * 0.5

    adjusted = calculate_power_constrained_metrics(10, 25, material, tool, budget_kw)

    assert adjusted.spindle_speed_rpm < nominal.spindle_speed_rpm
    assert math.isclose(adjusted.power_kw, budget_kw, rel_tol=1e-9)
    # Torque is unchanged — it does not depend on spindle speed.
    assert math.isclose(adjusted.torque_nm, nominal.torque_nm, rel_tol=1e-9)


def test_power_constrained_no_op_when_budget_comfortably_exceeds_nominal():
    material = get_material("Mild Steel")
    tool = get_tool("Carbide")

    nominal = calculate_drilling_metrics(10, 25, material, tool)
    budget_kw = nominal.power_kw * 2.0

    result = calculate_power_constrained_metrics(10, 25, material, tool, budget_kw)

    assert math.isclose(result.spindle_speed_rpm, nominal.spindle_speed_rpm, rel_tol=1e-9)
    assert math.isclose(result.power_kw, nominal.power_kw, rel_tol=1e-9)


def test_power_constrained_no_op_at_exact_equality_boundary():
    """FR-003: an available_power exactly equal to nominal power (within
    math.isclose's default rel_tol=1e-9) is "sufficient" — never triggers
    FR-002's reduction (spec.md Clarifications 2026-07-11)."""
    material = get_material("Mild Steel")
    tool = get_tool("Carbide")

    nominal = calculate_drilling_metrics(10, 25, material, tool)

    result = calculate_power_constrained_metrics(10, 25, material, tool, nominal.power_kw)

    assert math.isclose(result.spindle_speed_rpm, nominal.spindle_speed_rpm, rel_tol=1e-9)
    assert math.isclose(result.feed_rate_mm_min, nominal.feed_rate_mm_min, rel_tol=1e-9)
    assert math.isclose(result.machining_time_min, nominal.machining_time_min, rel_tol=1e-9)


def test_power_constrained_zero_budget_underflows_without_crashing():
    """calculate_power_constrained_metrics() does not itself validate
    available_power_kw (per its docstring): a zero budget produces a
    zero adjusted spindle speed, which underflows feed_rate_mm_min to
    exactly 0.0. calculate_drilling_metrics_at_rpm() guards this division
    explicitly (mirroring milling's and turning's identical guard):
    machining_time_min becomes inf rather than raising ZeroDivisionError.
    This is still why the processes/machining/drilling calculate() entry
    point MUST reject non-positive budgets as INFEASIBLE_POWER_BUDGET
    (FR-004) BEFORE calling this helper via the public API — the
    orchestration layer's own _reject_if_invalid() is what actually
    catches the resulting inf — but the formula layer no longer crashes
    outright either."""
    material = get_material("Mild Steel")
    tool = get_tool("Carbide")

    result = calculate_power_constrained_metrics(10, 25, material, tool, 0.0)

    assert result.spindle_speed_rpm == 0.0
    assert result.machining_time_min == float("inf")


def test_at_rpm_subnormal_spindle_speed_underflows_feed_rate_without_crashing():
    """A positive-subnormal spindle_speed_rpm (e.g. FIXED_RPM's
    target_rpm=5e-324, which validate_target_rpm() accepts — no lower
    bound beyond positivity) can make feed_rate_mm_min underflow to
    exactly 0.0. machining_time_min must not raise ZeroDivisionError for
    this — inf is the mathematically correct value at a zero feed rate,
    and is what the orchestration layer's finiteness check
    (__init__.py's _reject_if_invalid()) is designed to catch."""
    material = get_material("Mild Steel")
    tool = get_tool("Carbide")

    metrics = calculate_drilling_metrics_at_rpm(10, 25, material, tool, 5e-324)

    assert metrics.feed_rate_mm_min == 0.0
    assert metrics.machining_time_min == float("inf")


def test_at_rpm_arbitrary_precision_int_spindle_speed_does_not_overflow():
    """An int too large to convert to a C double (e.g. FIXED_RPM's
    target_rpm=10**1000, which validate_target_rpm() accepts) must not
    raise OverflowError from the first multiplication — inf is the
    mathematically sensible limit, caught by the orchestration layer's
    finiteness check afterwards."""
    material = get_material("Mild Steel")
    tool = get_tool("Carbide")

    metrics = calculate_drilling_metrics_at_rpm(10, 25, material, tool, 10**1000)

    assert metrics.spindle_speed_rpm == float("inf")
    assert metrics.power_kw == float("inf")


def test_power_constrained_tiny_budget_yields_tiny_positive_rpm():
    """No floor is imposed on the adjusted spindle speed (spec.md Edge
    Cases); an extremely small but positive budget still yields a valid,
    positive result rather than being rejected."""
    material = get_material("Mild Steel")
    tool = get_tool("Carbide")

    nominal = calculate_drilling_metrics(10, 25, material, tool)
    tiny_budget_kw = nominal.power_kw * 1e-6

    result = calculate_power_constrained_metrics(10, 25, material, tool, tiny_budget_kw)

    assert result.spindle_speed_rpm > 0
    assert math.isclose(result.power_kw, tiny_budget_kw, rel_tol=1e-9)
