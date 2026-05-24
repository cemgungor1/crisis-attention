from __future__ import annotations

import json
from pathlib import Path

import pandas as pd
from typer.testing import CliRunner

from crisis_attention.cli import app

FIXTURES = Path(__file__).parent / "fixtures"


class FakeResponse:
    def __init__(self, payload: dict) -> None:
        self._payload = payload

    def raise_for_status(self) -> None:
        return None

    def json(self) -> dict:
        return self._payload


def test_emdat_fetch_without_required_setup_prints_actionable_error(
    tmp_path: Path,
) -> None:
    config_path = tmp_path / "config.yaml"
    output_path = tmp_path / "emdat_public.json"
    config_path.write_text(
        """
date_range:
  start: "2020-01-01"
  end: "2024-12-31"
providers:
  emdat:
    enabled: true
filters:
  countries: []
  disaster_types: []
  min_affected: null
  min_deaths: null
""".strip(),
        encoding="utf-8",
    )

    result = CliRunner().invoke(
        app,
        ["emdat-fetch", "--config", str(config_path), "--output", str(output_path)],
        env={"EMDAT_API_KEY": "", "EMDAT_API_BASE_URL": ""},
    )

    assert result.exit_code != 0
    assert "EM-DAT API setup is missing" in result.output
    assert "EMDAT_API_KEY" in result.output
    assert "https://api.emdat.be/v1" in result.output
    assert str(output_path) in result.output


def test_emdat_fetch_with_fixture_writes_raw_response_and_prints_count(
    tmp_path: Path,
) -> None:
    config_path = tmp_path / "config.yaml"
    output_path = tmp_path / "emdat_public.json"
    fixture_path = FIXTURES / "emdat_public_emdat_response.json"
    config_path.write_text(
        """
date_range:
  start: "2020-01-01"
  end: "2024-12-31"
providers:
  emdat:
    enabled: true
filters:
  countries: []
  disaster_types: []
  min_affected: null
  min_deaths: null
""".strip(),
        encoding="utf-8",
    )

    result = CliRunner().invoke(
        app,
        [
            "emdat-fetch",
            "--config",
            str(config_path),
            "--output",
            str(output_path),
            "--fixture",
            str(fixture_path),
        ],
        env={"EMDAT_API_KEY": "", "EMDAT_API_BASE_URL": ""},
    )

    payload = json.loads(output_path.read_text(encoding="utf-8"))
    assert result.exit_code == 0
    assert "Cached 2 EM-DAT records" in result.output
    assert payload == json.loads(fixture_path.read_text(encoding="utf-8"))
    first_record = payload["data"]["public_emdat"]["data"][0]
    assert first_record["disno"] == "2023-0375-LBY"
    assert first_record["classif_key"] == "nat-met-sto-tro"
    assert first_record["total_deaths"] == 4352


def test_emdat_fetch_offline_reuses_existing_cache_without_credentials(
    tmp_path: Path,
) -> None:
    config_path = tmp_path / "config.yaml"
    output_path = tmp_path / "emdat_public.json"
    fixture_payload = json.loads(
        (FIXTURES / "emdat_public_emdat_response.json").read_text(encoding="utf-8")
    )
    config_path.write_text(
        """
date_range:
  start: "2020-01-01"
  end: "2024-12-31"
providers:
  emdat:
    enabled: true
filters:
  countries: []
  disaster_types: []
  min_affected: null
  min_deaths: null
""".strip(),
        encoding="utf-8",
    )
    output_path.write_text(json.dumps(fixture_payload), encoding="utf-8")

    result = CliRunner().invoke(
        app,
        [
            "emdat-fetch",
            "--config",
            str(config_path),
            "--output",
            str(output_path),
            "--offline",
        ],
        env={"EMDAT_API_KEY": "", "EMDAT_API_BASE_URL": ""},
    )

    assert result.exit_code == 0
    assert "Loaded 2 cached EM-DAT records" in result.output


def test_emdat_fixture_fetch_refuses_to_overwrite_without_force(
    tmp_path: Path,
) -> None:
    config_path = tmp_path / "config.yaml"
    output_path = tmp_path / "emdat_public.json"
    fixture_path = FIXTURES / "emdat_public_emdat_response.json"
    existing_payload = {"data": {"public_emdat": {"data": [{"disno": "old"}]}}}
    config_path.write_text(
        """
date_range:
  start: "2020-01-01"
  end: "2024-12-31"
providers:
  emdat:
    enabled: true
filters:
  countries: []
  disaster_types: []
  min_affected: null
  min_deaths: null
""".strip(),
        encoding="utf-8",
    )
    output_path.write_text(json.dumps(existing_payload), encoding="utf-8")

    result = CliRunner().invoke(
        app,
        [
            "emdat-fetch",
            "--config",
            str(config_path),
            "--output",
            str(output_path),
            "--fixture",
            str(fixture_path),
        ],
    )

    assert result.exit_code != 0
    assert "already exists" in result.output
    assert json.loads(output_path.read_text(encoding="utf-8")) == existing_payload


def test_emdat_fetch_uses_graphql_api_contract_and_date_filters(
    tmp_path: Path, monkeypatch
) -> None:
    config_path = tmp_path / "config.yaml"
    output_path = tmp_path / "emdat_public.json"
    payload = json.loads(
        (FIXTURES / "emdat_public_emdat_response.json").read_text(encoding="utf-8")
    )
    config_path.write_text(
        """
date_range:
  start: "2020-01-01"
  end: "2024-12-31"
providers:
  emdat:
    enabled: true
    api_base_url: "https://emdat.example.test/v1"
filters:
  countries: []
  disaster_types: []
  min_affected: null
  min_deaths: null
""".strip(),
        encoding="utf-8",
    )
    captured_request = {}

    def fake_get(url, *, json, headers, timeout):
        captured_request["url"] = url
        captured_request["json"] = json
        captured_request["headers"] = headers
        captured_request["timeout"] = timeout
        return FakeResponse(payload)

    monkeypatch.setattr("requests.get", fake_get)

    result = CliRunner().invoke(
        app,
        ["emdat-fetch", "--config", str(config_path), "--output", str(output_path)],
        env={"EMDAT_API_KEY": "test-api-key", "EMDAT_API_BASE_URL": ""},
    )

    assert result.exit_code == 0
    assert "Fetched 2 EM-DAT records" in result.output
    assert json.loads(output_path.read_text(encoding="utf-8")) == payload
    assert captured_request["url"] == "https://emdat.example.test/v1"
    assert captured_request["headers"] == {"Authorization": "test-api-key"}
    query = captured_request["json"]["query"]
    assert "public_emdat" in query
    assert "from: 2020" in query
    assert "to: 2024" in query
    assert "total_deaths" in query


def test_emdat_fetch_can_use_configured_graphql_query_file(
    tmp_path: Path, monkeypatch
) -> None:
    query_path = tmp_path / "emdat_query.graphql"
    config_path = tmp_path / "config.yaml"
    output_path = tmp_path / "emdat_public.json"
    query_path.write_text(
        """
query publicEmdat {
  public_emdat(filters: {from: {{start_year}}, to: {{end_year}}}) {
    data {
      disno
      custom_field_for_test
    }
  }
}
""".strip(),
        encoding="utf-8",
    )
    config_path.write_text(
        f"""
date_range:
  start: "2020-01-01"
  end: "2026-12-31"
providers:
  emdat:
    enabled: true
    api_base_url: "https://emdat.example.test/v1"
    query_file: "{query_path}"
filters:
  countries: []
  disaster_types: []
  min_affected: null
  min_deaths: null
""".strip(),
        encoding="utf-8",
    )
    payload = json.loads(
        (FIXTURES / "emdat_public_emdat_response.json").read_text(encoding="utf-8")
    )
    captured_request = {}

    def fake_get(url, *, json, headers, timeout):
        captured_request["json"] = json
        return FakeResponse(payload)

    monkeypatch.setattr("requests.get", fake_get)

    result = CliRunner().invoke(
        app,
        ["emdat-fetch", "--config", str(config_path), "--output", str(output_path)],
        env={"EMDAT_API_KEY": "test-api-key", "EMDAT_API_BASE_URL": ""},
    )

    assert result.exit_code == 0
    query = captured_request["json"]["query"]
    assert "from: 2020" in query
    assert "to: 2026" in query
    assert "custom_field_for_test" in query


def test_emdat_fetch_from_xlsx_source_file_writes_raw_public_table_cache(
    tmp_path: Path,
) -> None:
    config_path = tmp_path / "config.yaml"
    source_path = tmp_path / "emdat_export.xlsx"
    output_path = tmp_path / "emdat_public.json"
    config_path.write_text(
        """
date_range:
  start: "2020-01-01"
  end: "2026-12-31"
providers:
  emdat:
    enabled: true
filters:
  countries: []
  disaster_types: []
  min_affected: null
  min_deaths: null
""".strip(),
        encoding="utf-8",
    )
    pd.DataFrame(
        [
            {
                "DisNo.": "2025-0303-ECU",
                "Classification Key": "nat-geo-ear-gro",
                "Disaster Type": "Earthquake",
                "ISO": "ECU",
                "Country": "Ecuador",
                "Start Year": 2025,
                "Start Month": 4,
                "Start Day": 25,
                "Total Deaths": None,
                "Total Affected": 8512,
                "Entry Date": "2025-04-28",
                "Last Update": "2026-05-15",
            },
            {
                "DisNo.": "2026-0153-KEN",
                "Classification Key": "nat-hyd-flo-flo",
                "Disaster Type": "Flood",
                "ISO": "KEN",
                "Country": "Kenya",
                "Start Year": 2026,
                "Start Month": 3,
                "Start Day": 6,
                "Total Deaths": 59,
                "Total Affected": 27,
                "Entry Date": "2026-03-09",
                "Last Update": "2026-05-15",
            },
        ]
    ).to_excel(source_path, index=False)

    result = CliRunner().invoke(
        app,
        [
            "emdat-fetch",
            "--config",
            str(config_path),
            "--source-file",
            str(source_path),
            "--output",
            str(output_path),
        ],
    )

    payload = json.loads(output_path.read_text(encoding="utf-8"))
    records = payload["data"]["public_emdat"]["data"]
    assert result.exit_code == 0
    assert "Cached 2 EM-DAT records from file" in result.output
    assert payload["data"]["public_emdat"]["info"]["source"]["type"] == "xlsx"
    assert payload["data"]["public_emdat"]["info"]["source"]["path"] == str(source_path)
    assert records[0]["DisNo."] == "2025-0303-ECU"
    assert records[0]["Classification Key"] == "nat-geo-ear-gro"
    assert records[0]["Disaster Type"] == "Earthquake"
    assert records[0]["ISO"] == "ECU"


def test_emdat_fetch_from_project_xlsx_source_file(tmp_path: Path) -> None:
    project_source = Path("data/raw/emdat-2020_2026.xlsx")
    if not project_source.exists():
        return

    output_path = tmp_path / "emdat_public.json"
    result = CliRunner().invoke(
        app,
        [
            "emdat-fetch",
            "--source-file",
            str(project_source),
            "--output",
            str(output_path),
        ],
    )

    payload = json.loads(output_path.read_text(encoding="utf-8"))
    records = payload["data"]["public_emdat"]["data"]
    assert result.exit_code == 0
    assert len(records) > 0
    assert "DisNo." in records[0]
    assert "Classification Key" in records[0]
    assert "Disaster Type" in records[0]
