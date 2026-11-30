"""Day-count conventions and accrued interest.

The dashboard's quick pricing uses an idealised ``t = i/f`` grid. Real instruments
accrue interest on a **day-count convention**, and getting it wrong creates errors
that look tiny per period but accumulate over the life of the bond. This module
implements the common conventions and convention-consistent accrued interest.

Conventions supported (case-insensitive):

* ``ACT/365`` (Actual/365 Fixed) — actual days / 365.
* ``ACT/360`` (Actual/360) — actual days / 360 (money-market standard).
* ``30/360`` (US / Bond Basis) — 30-day months, 360-day year.
* ``ACT/ACT`` (Actual/Actual, ISDA) — actual days split across calendar years.

``year_fraction`` is the time measure used for discounting. ``accrued_interest``
uses the fraction of the current coupon period that has elapsed (ICMA-style for
ACT/ACT), which is how market accrued is quoted.
"""

from __future__ import annotations

from datetime import date


def _is_leap(y: int) -> bool:
    return (y % 4 == 0 and y % 100 != 0) or (y % 400 == 0)


def _days_in_year(y: int) -> int:
    return 366 if _is_leap(y) else 365


def _actual_days(d1: date, d2: date) -> int:
    return (d2 - d1).days


def _days_30_360(d1: date, d2: date) -> int:
    """US / Bond-basis 30/360 day count between two dates."""
    d1d, d2d = d1.day, d2.day
    if d1d == 31:
        d1d = 30
    if d2d == 31 and d1d == 30:
        d2d = 30
    return 360 * (d2.year - d1.year) + 30 * (d2.month - d1.month) + (d2d - d1d)


def _normalise(convention: str) -> str:
    c = convention.upper().replace(" ", "").replace("ACTUAL", "ACT")
    if c in ("ACT/365", "ACT/365F", "A365"):
        return "ACT/365"
    if c in ("ACT/360", "A360"):
        return "ACT/360"
    if c in ("30/360", "30U/360", "BOND", "30/360US"):
        return "30/360"
    if c in ("ACT/ACT", "ACT/ACTISDA", "ACT/ACT.ISDA"):
        return "ACT/ACT"
    raise ValueError(f"Unknown day-count convention: {convention!r}")


def year_fraction(d1: date, d2: date, convention: str) -> float:
    """Year fraction between ``d1`` and ``d2`` under ``convention`` (used for discounting)."""
    c = _normalise(convention)
    if c == "ACT/365":
        return _actual_days(d1, d2) / 365.0
    if c == "ACT/360":
        return _actual_days(d1, d2) / 360.0
    if c == "30/360":
        return _days_30_360(d1, d2) / 360.0
    # ACT/ACT (ISDA): split the period across calendar years.
    if d1.year == d2.year:
        return _actual_days(d1, d2) / _days_in_year(d1.year)
    stub1 = (date(d1.year + 1, 1, 1) - d1).days / _days_in_year(d1.year)
    stub2 = (d2 - date(d2.year, 1, 1)).days / _days_in_year(d2.year)
    return stub1 + (d2.year - d1.year - 1) + stub2


def accrued_interest(prev_coupon: date, settlement: date, next_coupon: date,
                     coupon: float, freq: int, convention: str, face: float = 100.0) -> float:
    """Accrued interest per ``face`` as of ``settlement``.

    Uses the fraction of the current coupon period that has elapsed, measured with
    the convention's own day count (actual days for ACT/*, 30/360 days otherwise).
    """
    periodic = face * (coupon / 100.0) / freq
    c = _normalise(convention)
    if c == "30/360":
        num = _days_30_360(prev_coupon, settlement)
        den = _days_30_360(prev_coupon, next_coupon)
    else:
        num = _actual_days(prev_coupon, settlement)
        den = _actual_days(prev_coupon, next_coupon)
    if den == 0:
        return 0.0
    return periodic * num / den


def coupon_schedule(settlement: date, maturity: date, freq: int) -> list[date]:
    """Coupon dates strictly after ``settlement`` up to ``maturity``, rolled back from maturity."""
    months = 12 // freq
    dates: list[date] = []
    d = maturity
    while d > settlement:
        dates.append(d)
        # step back one coupon period
        y, m = d.year, d.month - months
        while m <= 0:
            m += 12
            y -= 1
        day = min(maturity.day, _last_day(y, m))
        d = date(y, m, day)
    return sorted(dates)


def _last_day(year: int, month: int) -> int:
    if month == 12:
        return 31
    return (date(year, month + 1, 1) - date(year, month, 1)).days


def price_dated(pillars, coupon: float, settlement: date, maturity: date, freq: int,
                convention: str, z_spread: float = 0.0, face: float = 100.0) -> dict:
    """Price a bond on real dates with a day-count convention.

    Discounts each coupon date by ``exp(-(z(t)+s)·t)`` where ``t`` is the year
    fraction from settlement under the convention. Returns clean/dirty price and
    accrued interest.
    """
    from .curve import interp_zero, discount_factor

    dates = coupon_schedule(settlement, maturity, freq)
    periodic = face * (coupon / 100.0) / freq
    dirty = 0.0
    for i, d in enumerate(dates):
        t = year_fraction(settlement, d, convention)
        cf = periodic + (face if i == len(dates) - 1 else 0.0)
        dirty += cf * discount_factor(interp_zero(pillars, t) + z_spread, t)
    # accrued from the previous coupon (one period before the first future coupon)
    first = dates[0]
    months = 12 // freq
    y, m = first.year, first.month - months
    while m <= 0:
        m += 12
        y -= 1
    prev = date(y, m, min(maturity.day, _last_day(y, m)))
    accrued = accrued_interest(prev, settlement, first, coupon, freq, convention, face)
    return {"dirty": dirty, "accrued": accrued, "clean": dirty - accrued,
            "settlement": settlement, "n_coupons": len(dates)}
