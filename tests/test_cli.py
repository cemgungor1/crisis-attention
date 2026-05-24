from pathlib import Path
import json

from typer.testing import CliRunner

from crisis_attention.cli import app


def test_config_summary_reports_config_and_missing_optional_provider_setup(
    tmp_path: Path,
) -> None:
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
    enabled: true
filters:
  countries: []
  disaster_types:
    - flood
  min_affected: null
  min_deaths: 10
""".strip(),
        encoding="utf-8",
    )

    result = CliRunner().invoke(
        app,
        ["config-summary", "--config", str(config_path)],
        env={
            "RELIEFWEB_APP_NAME": "",
            "EMDAT_USERNAME": "",
            "EMDAT_PASSWORD": "",
        },
    )

    assert result.exit_code == 0
    assert "Date range: 2020-01-01 to 2020-12-31" in result.output
    assert "Enabled providers: reliefweb, emdat" in result.output
    assert "Countries: no filtering" in result.output
    assert "Disaster types: flood" in result.output
    assert "Minimum affected: no threshold" in result.output
    assert "Minimum deaths: 10" in result.output
    assert "ReliefWeb app name is not set" in result.output
    assert "EM-DAT credentials are not set" in result.output


def test_config_summary_can_emit_machine_readable_json(tmp_path: Path) -> None:
    config_path = tmp_path / "config.yaml"
    config_path.write_text(
        """
date_range:
  start: "2021-01-01"
  end: "2021-12-31"
providers:
  reliefweb:
    enabled: false
  emdat:
    enabled: true
filters:
  countries:
    - HT
  disaster_types: []
  min_affected: 1000
  min_deaths: null
""".strip(),
        encoding="utf-8",
    )

    result = CliRunner().invoke(
        app,
        ["config-summary", "--config", str(config_path), "--format", "json"],
    )

    assert result.exit_code == 0
    summary = json.loads(result.output)
    assert summary["date_range"] == {"start": "2021-01-01", "end": "2021-12-31"}
    assert summary["enabled_providers"] == ["emdat"]
    assert summary["filters"]["countries"] == ["HT"]
    assert summary["filters"]["disaster_types"] == []
    assert summary["filters"]["min_affected"] == 1000
    assert summary["filters"]["min_deaths"] is None
