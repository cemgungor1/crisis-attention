from __future__ import annotations

from pathlib import Path

import pytest

from crisis_attention.halflife_config import (
    CollectionGroups,
    load_collections,
    load_crises,
)


def test_load_crises_drops_sentinel_rows(tmp_path: Path) -> None:
    csv = tmp_path / "crises.csv"
    csv.write_text(
        "id,name,type,country,onset_date,deaths_approx,query\n"
        'real_one,Real,disaster,TR,2023-02-06,55000,"\"Turkey earthquake\""\n'
        "buffer,PLACEHOLDER_REMOVE,disaster,XX,2020-01-01,0,REMOVE THIS ROW\n",
        encoding="utf-8",
    )
    frame = load_crises(csv)
    assert list(frame["id"]) == ["real_one"]
    assert (frame["country"] == "XX").sum() == 0
    assert frame.iloc[0]["deaths_approx"] == 55000


def test_load_collections_skips_blank_ids_with_warning(tmp_path: Path) -> None:
    csv = tmp_path / "collections.csv"
    csv.write_text(
        "group,country,collection_id\n"
        "western,United States,34412234\n"
        "western,Canada,\n"  # blank -> skipped with a warning
        "non_western,India,34412118\n",
        encoding="utf-8",
    )
    with pytest.warns(UserWarning, match="blank id"):
        groups = load_collections(csv)
    assert groups.western == [34412234]
    assert groups.non_western == [34412118]


def test_collection_groups_scope_ids() -> None:
    groups = CollectionGroups(western=[1, 2], non_western=[3, 4])
    assert groups.ids_for_scope("overall") == [1, 2, 3, 4]
    assert groups.ids_for_scope("western") == [1, 2]
    assert groups.ids_for_scope("nonwestern") == [3, 4]
    with pytest.raises(ValueError):
        groups.ids_for_scope("bogus")
