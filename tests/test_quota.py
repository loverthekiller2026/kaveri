from datetime import datetime
from zoneinfo import ZoneInfo
from app.core.quota import current_window

IST = ZoneInfo("Asia/Kolkata")

def test_window_before_noon():
    key, start, end = current_window(datetime(2026, 11, 7, 12, 59, tzinfo=IST))
    assert start.hour == 1 and end.hour == 13
    assert end - start == __import__("datetime").timedelta(hours=12)

def test_window_at_one_pm():
    key, start, end = current_window(datetime(2026, 11, 7, 13, 0, tzinfo=IST))
    assert start.hour == 13 and end.hour == 1
    assert end.date() > start.date() or end.hour == 1
