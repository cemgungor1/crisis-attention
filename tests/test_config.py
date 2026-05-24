from pathlib import Path

from crisis_attention.config import load_config


def test_load_config_accepts_empty_lists_and_null_thresholds(tmp_path: Path) -> None:
    config_path = tmp_path / "config.yaml"
    config_path.write_text(
        """
date_range:
  start: "2020-01-01"
  end: "2020-12-31"
providers:
  reliefweb:
    enabled: true
  emdat:
    enabled: false
filters:
  countries: []
  disaster_types: []
  min_affected: null
  min_deaths: null
""".strip(),
        encoding="utf-8",
    )

    config = load_config(config_path)

    assert config.filters.countries == []
    assert config.filters.disaster_types == []
    assert config.filters.min_affected is None
    assert config.filters.min_deaths is None
