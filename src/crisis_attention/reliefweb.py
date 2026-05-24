from __future__ import annotations

import json
import os
from dataclasses import dataclass
from pathlib import Path

import requests

from crisis_attention.config import PipelineConfig

DEFAULT_RELIEFWEB_BASE_URL = "https://api.reliefweb.int/v2"


@dataclass(frozen=True)
class ReliefWebFetchResult:
    output_path: Path
    record_count: int
    source: str


def fetch_reliefweb_disasters(
    config: PipelineConfig,
    output_path: Path,
    *,
    force: bool = False,
    timeout: int = 30,
) -> ReliefWebFetchResult:
    if output_path.exists() and not force:
        raise FileExistsError(f"Raw ReliefWeb snapshot already exists: {output_path}")

    app_name = reliefweb_app_name(config)
    if not app_name:
        raise RuntimeError(
            "ReliefWeb API setup is missing and no cache can be reused. "
            "Set RELIEFWEB_APP_NAME in .env or providers.reliefweb.app_name in config, "
            f"or run with --offline after creating {output_path}."
        )

    payload = requests.post(
        f"{reliefweb_base_url(config)}/disasters",
        params={"appname": app_name},
        json=_disaster_request_body(config),
        timeout=timeout,
    )
    payload.raise_for_status()
    raw_response = payload.json()

    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(
        json.dumps(raw_response, indent=2, sort_keys=True),
        encoding="utf-8",
    )
    return ReliefWebFetchResult(
        output_path=output_path,
        record_count=_record_count(raw_response),
        source="api",
    )


def load_cached_reliefweb_disasters(cache_path: Path) -> ReliefWebFetchResult:
    if not cache_path.exists():
        raise FileNotFoundError(f"No ReliefWeb raw snapshot found: {cache_path}")

    raw_response = json.loads(cache_path.read_text(encoding="utf-8"))
    return ReliefWebFetchResult(
        output_path=cache_path,
        record_count=_record_count(raw_response),
        source="cache",
    )


def reliefweb_app_name(config: PipelineConfig) -> str | None:
    provider = config.providers.get("reliefweb")
    configured_app_name = provider.app_name if provider else None
    return os.getenv("RELIEFWEB_APP_NAME") or configured_app_name


def reliefweb_base_url(config: PipelineConfig) -> str:
    provider = config.providers.get("reliefweb")
    return (
        os.getenv("RELIEFWEB_API_BASE_URL")
        or (provider.api_base_url if provider and provider.api_base_url else None)
        or DEFAULT_RELIEFWEB_BASE_URL
    ).rstrip("/")


def _disaster_request_body(config: PipelineConfig) -> dict:
    return {
        "profile": "full",
        "limit": 1000,
        "filter": {
            "conditions": [
                {
                    "field": "date.created",
                    "value": {
                        "from": config.date_range.start,
                        "to": config.date_range.end,
                    },
                }
            ]
        },
    }


def _record_count(raw_response: dict) -> int:
    data = raw_response.get("data", [])
    if isinstance(data, list):
        return len(data)
    return int(raw_response.get("count", 0))
