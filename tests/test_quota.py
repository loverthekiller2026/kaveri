from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from app.core.quota import current_window, usable_limits

IST = ZoneInfo("Asia/Kolkata")


def test_window_before_noon():
    _, start, end = current_window(datetime(2026, 11, 7, 12, 59, tzinfo=IST))
    assert start == datetime(2026, 11, 7, 1, 0, tzinfo=IST)
    assert end == datetime(2026, 11, 7, 13, 0, tzinfo=IST)


def test_window_at_one_pm():
    _, start, end = current_window(datetime(2026, 11, 7, 13, 0, tzinfo=IST))
    assert start == datetime(2026, 11, 7, 13, 0, tzinfo=IST)
    assert end == datetime(2026, 11, 8, 1, 0, tzinfo=IST)


def test_window_before_one_am_uses_previous_day_window():
    _, start, end = current_window(datetime(2026, 11, 8, 0, 59, tzinfo=IST))
    assert start == datetime(2026, 11, 7, 13, 0, tzinfo=IST)
    assert end == datetime(2026, 11, 8, 1, 0, tzinfo=IST)


def test_window_at_one_am_starts_new_window():
    _, start, end = current_window(datetime(2026, 11, 8, 1, 0, tzinfo=IST))
    assert start == datetime(2026, 11, 8, 1, 0, tzinfo=IST)
    assert end == datetime(2026, 11, 8, 13, 0, tzinfo=IST)


def test_emergency_reserve_is_excluded_from_usable_budget():
    assert usable_limits(180, 100000, 15) == (153, 85000)


def test_reserve_is_clamped():
    assert usable_limits(180, 100000, 99) == (90, 50000)
