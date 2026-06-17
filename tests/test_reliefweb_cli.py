from __future__ import annotations

import json
from pathlib import Path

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


def test_reliefweb_fetch_writes_raw_response_and_prints_count(
    tmp_path: Path, monkeypatch
) -> None:
    config_path = tmp_path / "config.yaml"
    output_path = tmp_path / "reliefweb_disasters.json"
    config_path.write_text(
        """
date_range:
  start: "2024-01-01"
  end: "2024-12-31"
providers:
  reliefweb:
    enabled: true
filters:
  countries: []
  disaster_types: []
  min_affected: null
  min_deaths: null
""".strip(),
        encoding="utf-8",
    )
    payload = _load_fixture("reliefweb_disasters_response.json")
    captured_request = {}

    def fake_post(url, *, params, json, timeout):
        captured_request["url"] = url
        captured_request["params"] = params
        captured_request["json"] = json
        captured_request["timeout"] = timeout
        return FakeResponse(payload)

    monkeypatch.setattr("requests.post", fake_post)

    result = CliRunner().invoke(
        app,
        [
            "reliefweb-fetch",
            "--config",
            str(config_path),
            "--output",
            str(output_path),
        ],
        env={"RELIEFWEB_APP_NAME": "test-app"},
    )

    assert result.exit_code == 0
    assert "Fetched 2 ReliefWeb disaster records" in result.output
    assert json.loads(output_path.read_text(encoding="utf-8")) == payload
    assert captured_request["url"] == "https://api.reliefweb.int/v2/disasters"
    assert captured_request["params"] == {"appname": "test-app"}
    assert captured_request["json"]["filter"]["conditions"] == [
        {
            "field": "date.created",
            "value": {"from": "2024-01-01", "to": "2024-12-31"},
        }
    ]
    first_record = payload["data"][0]
    assert first_record["href"].startswith("https://api.reliefweb.int/v2/disasters/")
    assert first_record["fields"]["date"]["event"] == "2023-10-07T00:00:00+00:00"
    assert first_record["fields"]["primary_country"]["iso3"] == "AFG"
    assert first_record["fields"]["primary_type"]["name"] == "Earthquake"


def test_reliefweb_fetch_refuses_to_overwrite_existing_snapshot_before_fetching(
    tmp_path: Path, monkeypatch
) -> None:
    config_path = tmp_path / "config.yaml"
    output_path = tmp_path / "reliefweb_disasters.json"
    existing_payload = {"data": [{"id": "existing"}]}
    config_path.write_text(
        """
date_range:
  start: "2024-01-01"
  end: "2024-12-31"
providers:
  reliefweb:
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

    def fail_if_called(*args, **kwargs):
        raise AssertionError("HTTP should not be called when the raw snapshot exists")

    monkeypatch.setattr("requests.post", fail_if_called)

    result = CliRunner().invoke(
        app,
        [
            "reliefweb-fetch",
            "--config",
            str(config_path),
            "--output",
            str(output_path),
        ],
        env={"RELIEFWEB_APP_NAME": "test-app"},
    )

    assert result.exit_code != 0
    assert "already exists" in result.output
    assert json.loads(output_path.read_text(encoding="utf-8")) == existing_payload


def test_reliefweb_fetch_offline_reuses_existing_snapshot_without_api_setup(
    tmp_path: Path, monkeypatch
) -> None:
    config_path = tmp_path / "config.yaml"
    output_path = tmp_path / "reliefweb_disasters.json"
    config_path.write_text(
        """
date_range:
  start: "2024-01-01"
  end: "2024-12-31"
providers:
  reliefweb:
    enabled: true
filters:
  countries: []
  disaster_types: []
  min_affected: null
  min_deaths: null
""".strip(),
        encoding="utf-8",
    )
    output_path.write_text(
        json.dumps({"data": [{"id": "1001"}, {"id": "1002"}, {"id": "1003"}]}),
        encoding="utf-8",
    )

    def fail_if_called(*args, **kwargs):
        raise AssertionError("HTTP should not be called in offline mode")

    monkeypatch.setattr("requests.post", fail_if_called)

    result = CliRunner().invoke(
        app,
        [
            "reliefweb-fetch",
            "--config",
            str(config_path),
            "--output",
            str(output_path),
            "--offline",
        ],
        env={"RELIEFWEB_APP_NAME": ""},
    )

    assert result.exit_code == 0
    assert "Loaded 3 cached ReliefWeb disaster records" in result.output


def test_reliefweb_fetch_without_api_setup_or_cache_explains_required_setup(
    tmp_path: Path,
) -> None:
    config_path = tmp_path / "config.yaml"
    output_path = tmp_path / "missing_reliefweb_disasters.json"
    config_path.write_text(
        """
date_range:
  start: "2024-01-01"
  end: "2024-12-31"
providers:
  reliefweb:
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
            "reliefweb-fetch",
            "--config",
            str(config_path),
            "--output",
            str(output_path),
        ],
        env={"RELIEFWEB_APP_NAME": ""},
    )

    assert result.exit_code != 0
    assert "ReliefWeb API setup is missing" in result.output
    assert "RELIEFWEB_APP_NAME" in result.output
    assert str(output_path) in result.output


def test_reliefweb_fetch_uses_provider_base_url_and_app_name_from_config(
    tmp_path: Path, monkeypatch
) -> None:
    config_path = tmp_path / "config.yaml"
    output_path = tmp_path / "reliefweb_disasters.json"
    config_path.write_text(
        """
date_range:
  start: "2024-01-01"
  end: "2024-12-31"
providers:
  reliefweb:
    enabled: true
    api_base_url: "https://reliefweb.example.test/v2"
    app_name: "config-app"
filters:
  countries: []
  disaster_types: []
  min_affected: null
  min_deaths: null
""".strip(),
        encoding="utf-8",
    )
    captured_request = {}

    def fake_post(url, *, params, json, timeout):
        captured_request["url"] = url
        captured_request["params"] = params
        return FakeResponse({"data": []})

    monkeypatch.setattr("requests.post", fake_post)

    result = CliRunner().invoke(
        app,
        [
            "reliefweb-fetch",
            "--config",
            str(config_path),
            "--output",
            str(output_path),
        ],
        # Pin the base-URL env var empty so a developer's local .env
        # (RELIEFWEB_API_BASE_URL is set in .env.example) cannot override the
        # config value this test asserts on.
        env={"RELIEFWEB_APP_NAME": "", "RELIEFWEB_API_BASE_URL": ""},
    )

    assert result.exit_code == 0
    assert captured_request["url"] == "https://reliefweb.example.test/v2/disasters"
    assert captured_request["params"] == {"appname": "config-app"}


def test_reliefweb_fetch_force_overwrites_existing_snapshot(
    tmp_path: Path, monkeypatch
) -> None:
    config_path = tmp_path / "config.yaml"
    output_path = tmp_path / "reliefweb_disasters.json"
    config_path.write_text(
        """
date_range:
  start: "2024-01-01"
  end: "2024-12-31"
providers:
  reliefweb:
    enabled: true
filters:
  countries: []
  disaster_types: []
  min_affected: null
  min_deaths: null
""".strip(),
        encoding="utf-8",
    )
    output_path.write_text(json.dumps({"data": [{"id": "old"}]}), encoding="utf-8")
    new_payload = {"data": [{"id": "new"}]}

    def fake_post(url, *, params, json, timeout):
        return FakeResponse(new_payload)

    monkeypatch.setattr("requests.post", fake_post)

    result = CliRunner().invoke(
        app,
        [
            "reliefweb-fetch",
            "--config",
            str(config_path),
            "--output",
            str(output_path),
            "--force",
        ],
        env={"RELIEFWEB_APP_NAME": "test-app"},
    )

    assert result.exit_code == 0
    assert json.loads(output_path.read_text(encoding="utf-8")) == new_payload


def _load_fixture(name: str) -> dict:
    return json.loads((FIXTURES / name).read_text(encoding="utf-8"))
