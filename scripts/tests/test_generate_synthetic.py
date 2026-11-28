import itertools
import json
from datetime import date, timedelta
from pathlib import Path

import generate_synthetic
import pandas as pd
import prepare_m5


def _header(path: Path) -> str:
    return path.read_text().splitlines()[0]


def _files(root: Path) -> dict[str, bytes]:
    return {p.relative_to(root).as_posix(): p.read_bytes() for p in root.rglob("*") if p.is_file()}


def test_same_layout_and_columns_as_prepare_m5(m5_mini, tmp_path):
    sales, calendar, prices = m5_mini
    raw = tmp_path / "raw"
    raw.mkdir()
    sales.to_csv(raw / "sales_train_evaluation.csv", index=False)
    calendar.to_csv(raw / "calendar.csv", index=False)
    prices.to_csv(raw / "sell_prices.csv", index=False)
    assert prepare_m5.main(["--raw-dir", str(raw), "--out-dir", str(tmp_path / "ref")]) == 0

    assert generate_synthetic.main(["--out-dir", str(tmp_path / "syn")]) == 0

    reference = sorted((tmp_path / "ref").rglob("*.csv"))
    assert len(reference) == 8
    for ref in reference:
        relative = ref.relative_to(tmp_path / "ref")
        assert (tmp_path / "syn" / relative).is_file(), relative
        assert _header(tmp_path / "syn" / relative) == _header(ref), relative


def test_deterministic_for_seed(tmp_path):
    for run, seed in (("a", "7"), ("b", "7"), ("c", "8")):
        argv = ["--out-dir", str(tmp_path / run), "--seed", seed, "--bad-rows", "3"]
        assert generate_synthetic.main(argv) == 0
    assert _files(tmp_path / "a") == _files(tmp_path / "b")
    wide = "landing/sales_wide/sales_wide.csv"
    assert _files(tmp_path / "a")[wide] != _files(tmp_path / "c")[wide]


def _feed(out_dir: Path) -> pd.DataFrame:
    path = out_dir / "feed" / "week=1" / "sales_feed_week_1.csv"
    return pd.read_csv(path, keep_default_na=False)


def _failing(feed: pd.DataFrame, stores: list[str]) -> int:
    valid = (feed["units"] >= 0) & (feed["item_id"] != "") & feed["store_id"].isin(stores)
    return int((~valid).sum())


def test_bad_rows_count(tmp_path, capsys):
    stores = ["CA_1", "TX_1"]
    generate_synthetic.main(["--out-dir", str(tmp_path / "clean")])
    assert _failing(_feed(tmp_path / "clean"), stores) == 0

    capsys.readouterr()
    generate_synthetic.main(["--out-dir", str(tmp_path / "bad"), "--bad-rows", "5"])
    assert capsys.readouterr().out.splitlines()[-1] == "bad_rows=5"
    feed = _feed(tmp_path / "bad")
    assert _failing(feed, stores) == 5
    assert feed["date"].between("2016-03-28", "2016-04-03").all()


def test_weather_files_cover_history(tmp_path):
    generate_synthetic.main(["--out-dir", str(tmp_path)])
    daily = tmp_path / "open_meteo" / "daily"
    assert sorted(p.name for p in daily.iterdir()) == ["houston", "los_angeles"]  # CA_1, TX_1
    for location in daily.iterdir():
        windows = sorted(
            tuple(date.fromisoformat(part) for part in path.stem.split("_"))
            for path in location.glob("*.json")
        )
        assert windows[0][0] == date(2014, 4, 26) and windows[-1][1] == date(2016, 4, 24)
        for (_, previous_end), (start, _) in itertools.pairwise(windows):
            assert start == previous_end + timedelta(days=1)
        for start, end in windows:
            days = (end - start).days + 1
            assert days <= 366
            payload = json.loads((location / f"{start}_{end}.json").read_text())
            daily_values = payload["daily"]
            assert daily_values["time"][0] == str(start) and daily_values["time"][-1] == str(end)
            for key in ("temperature_2m_max", "temperature_2m_min", "precipitation_sum"):
                assert len(daily_values[key]) == days
            pairs = zip(
                daily_values["temperature_2m_min"], daily_values["temperature_2m_max"], strict=True
            )
            assert all(low <= high for low, high in pairs)
            assert min(daily_values["precipitation_sum"]) >= 0
