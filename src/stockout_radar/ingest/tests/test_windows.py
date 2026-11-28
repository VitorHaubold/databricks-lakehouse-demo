import itertools
from datetime import date, timedelta

from stockout_radar.config import HISTORY_START
from stockout_radar.ingest import DateWindow, landing_file, next_windows


def test_windows_from_scratch():
    windows = next_windows(None, date(2016, 4, 24))
    assert len(windows) == 2  # 730 days at up to 366 per window
    assert windows[0] == DateWindow(HISTORY_START, date(2015, 4, 26))
    assert windows[-1].end == date(2016, 4, 24)
    for before, after in itertools.pairwise(windows):
        assert after.start == before.end + timedelta(days=1)


def test_windows_resume_after_watermark():
    windows = next_windows(date(2016, 4, 17), date(2016, 4, 24))
    assert windows == [DateWindow(date(2016, 4, 18), date(2016, 4, 24))]


def test_windows_empty_when_caught_up():
    assert next_windows(date(2016, 4, 24), date(2016, 4, 24)) == []
    assert next_windows(date(2016, 4, 25), date(2016, 4, 24)) == []
    assert next_windows(None, HISTORY_START - timedelta(days=1)) == []


def test_windows_never_exceed_max_days():
    first = date(2020, 1, 1)
    upper = first + timedelta(days=999)
    windows = next_windows(None, upper, first=first)
    assert all((w.end - w.start).days + 1 <= 366 for w in windows)
    assert windows[0].start == first
    assert windows[-1].end == upper
    assert sum((w.end - w.start).days + 1 for w in windows) == 1000


def test_landing_file_path():
    window = DateWindow(date(2014, 4, 26), date(2015, 4, 26))
    assert landing_file("houston", window) == "daily/houston/2014-04-26_2015-04-26.json"
