from __future__ import annotations

import datetime as dt
from pathlib import Path

import pandas as pd

from crisis_attention.halflife_config import CollectionGroups
from crisis_attention import mediacloud_fetch


class FakeSearchApi:
    def __init__(self, rows: list[dict]) -> None:
        self._rows = rows
        self.calls = 0

    def story_count_over_time(self, query, start, end, collection_ids):
        self.calls += 1
        return self._rows


def _crisis_row() -> pd.Series:
    return pd.Series({
        "id": "test_crisis",
        "query": '"earthquake"',
        "onset_date": dt.date(2023, 2, 6),
    })


def test_to_tidy_normalises_rows() -> None:
    rows = [
        {"date": dt.date(2023, 2, 6), "total_count": 1000, "count": 23, "ratio": 0.023},
        {"date": dt.date(2023, 2, 7), "total_count": 1100, "count": 40, "ratio": 0.036},
    ]
    frame = mediacloud_fetch._to_tidy(rows)
    assert list(frame.columns) == ["date", "count", "ratio", "total_count"]
    assert len(frame) == 2
    assert pd.api.types.is_datetime64_any_dtype(frame["date"])


def test_fetch_crisis_writes_cache_then_reuses_it(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setattr(mediacloud_fetch, "RAW_CACHE_DIR", tmp_path)
    monkeypatch.setattr(mediacloud_fetch.time, "sleep", lambda *_: None)
    rows = [{"date": dt.date(2023, 2, 6), "total_count": 1000, "count": 23, "ratio": 0.023}]
    fake = FakeSearchApi(rows)
    groups = CollectionGroups(western=[1], non_western=[2])

    frames = mediacloud_fetch.fetch_crisis(_crisis_row(), groups, mc=fake)
    assert set(frames) == {"overall", "western", "nonwestern"}
    assert fake.calls == 3  # one per scope
    assert (tmp_path / "test_crisis_overall.parquet").exists()

    # second call must read from cache, never hitting the API again
    reuse = FakeSearchApi(rows)
    frames2 = mediacloud_fetch.fetch_crisis(_crisis_row(), groups, mc=reuse)
    assert reuse.calls == 0
    assert len(frames2["overall"]) == 1


def test_fetch_crisis_force_repulls(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setattr(mediacloud_fetch, "RAW_CACHE_DIR", tmp_path)
    monkeypatch.setattr(mediacloud_fetch.time, "sleep", lambda *_: None)
    rows = [{"date": dt.date(2023, 2, 6), "total_count": 1000, "count": 23, "ratio": 0.023}]
    groups = CollectionGroups(western=[1], non_western=[2])

    mediacloud_fetch.fetch_crisis(_crisis_row(), groups, mc=FakeSearchApi(rows))
    forced = FakeSearchApi(rows)
    mediacloud_fetch.fetch_crisis(_crisis_row(), groups, mc=forced, force=True)
    assert forced.calls == 3


def test_window_bounds_is_120_days() -> None:
    start, end = mediacloud_fetch.window_bounds(dt.date(2023, 2, 6))
    assert start == dt.date(2023, 2, 6)
    assert (end - start).days == 120
