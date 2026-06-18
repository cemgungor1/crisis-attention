from __future__ import annotations

import pytest

from crisis_attention import geo


def test_proximity_returns_positive_km() -> None:
    assert geo.proximity("TR") > 0


def test_ukraine_closer_to_western_europe_than_indonesia() -> None:
    # H2 sanity: geopolitically proximate crises are geographically closer
    assert geo.proximity("UA") < geo.proximity("ID")


def test_unknown_country_raises() -> None:
    with pytest.raises(KeyError):
        geo.proximity("ZZ")
