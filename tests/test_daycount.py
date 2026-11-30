"""Tests for day-count conventions and accrued interest."""

from datetime import date

import pytest

from fixed_income.daycount import (
    accrued_interest,
    coupon_schedule,
    price_dated,
    year_fraction,
)
from fixed_income.data_io import load_govt_bonds, risk_free_curve


def test_30_360_half_year():
    assert year_fraction(date(2024, 1, 15), date(2024, 7, 15), "30/360") == pytest.approx(0.5)


def test_act_365_full_year():
    assert year_fraction(date(2024, 1, 1), date(2024, 12, 31), "ACT/365") == pytest.approx(365 / 365)


def test_act_360_is_larger_than_act_365():
    d1, d2 = date(2024, 1, 1), date(2024, 7, 1)
    assert year_fraction(d1, d2, "ACT/360") > year_fraction(d1, d2, "ACT/365")


def test_conventions_give_distinct_fractions():
    d1, d2 = date(2024, 1, 1), date(2024, 7, 1)  # 182 days, leap year
    vals = {c: round(year_fraction(d1, d2, c), 5)
            for c in ["ACT/365", "ACT/360", "30/360", "ACT/ACT"]}
    assert len(set(vals.values())) == 4  # all different


def test_act_act_across_leap_boundary():
    yf = year_fraction(date(2023, 7, 1), date(2024, 7, 1), "ACT/ACT")
    assert yf == pytest.approx(1.0014, abs=1e-3)
    assert yf > 1.0


def test_accrued_halfway_is_half_the_periodic_coupon():
    # ~Half-way through a regular period -> ~half of the periodic coupon (2/2 = 1.0).
    a = accrued_interest(date(2024, 1, 15), date(2024, 4, 15), date(2024, 7, 15), 4.0, 2, "ACT/365")
    assert a == pytest.approx(1.0, abs=1e-9)


def test_accrued_differs_by_convention():
    kw = dict(coupon=6.0, freq=2)
    a30 = accrued_interest(date(2024, 2, 15), date(2024, 3, 31), date(2024, 8, 15), convention="30/360", **kw)
    aact = accrued_interest(date(2024, 2, 15), date(2024, 3, 31), date(2024, 8, 15), convention="ACT/365", **kw)
    assert a30 != pytest.approx(aact)
    assert a30 == pytest.approx(0.7667, abs=1e-3)
    assert aact == pytest.approx(0.7418, abs=1e-3)


def test_unknown_convention_raises():
    with pytest.raises(ValueError, match="Unknown day-count convention"):
        year_fraction(date(2024, 1, 1), date(2024, 2, 1), "WHATEVER/999")


def test_coupon_schedule_rolls_back_from_maturity():
    sched = coupon_schedule(date(2026, 3, 10), date(2029, 6, 15), 2)
    assert sched[-1] == date(2029, 6, 15)
    assert all(d > date(2026, 3, 10) for d in sched)
    assert sched == sorted(sched)
    assert len(sched) == 7


def test_price_dated_clean_plus_accrued_equals_dirty():
    pillars = risk_free_curve(load_govt_bonds())
    r = price_dated(pillars, 4.0, date(2026, 3, 10), date(2029, 6, 15), 2, "ACT/365", z_spread=0.006)
    assert r["clean"] + r["accrued"] == pytest.approx(r["dirty"])
    assert r["accrued"] >= 0
    assert r["dirty"] > 0
