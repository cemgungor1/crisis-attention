import json
import os
from dataclasses import dataclass
from pathlib import Path

import requests
import pandas as pd

from crisis_attention.config import PipelineConfig

DEFAULT_EMDAT_API_BASE_URL = "https://api.emdat.be/v1"
DEFAULT_EMDAT_QUERY_FILE = Path("configs/emdat_public_query.graphql")


@dataclass(frozen=True)
class EmdatFetchResult:
    output_path: Path
    record_count: int
    source: str


def cache_emdat_fixture(
    fixture_path: Path,
    output_path: Path,
    *,
    force: bool = False,
) -> EmdatFetchResult:
    if output_path.exists() and not force:
        raise FileExistsError(f"Raw EM-DAT snapshot already exists: {output_path}")

    raw_response = json.loads(fixture_path.read_text(encoding="utf-8"))
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(
        json.dumps(raw_response, indent=2, sort_keys=True),
        encoding="utf-8",
    )
    return EmdatFetchResult(
        output_path=output_path,
        record_count=emdat_record_count(raw_response),
        source="fixture",
    )


def cache_emdat_source_file(
    source_path: Path,
    output_path: Path,
    *,
    force: bool = False,
) -> EmdatFetchResult:
    if output_path.exists() and not force:
        raise FileExistsError(f"Raw EM-DAT snapshot already exists: {output_path}")

    raw_response = _read_public_table_file(source_path)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(
        json.dumps(raw_response, indent=2, sort_keys=True),
        encoding="utf-8",
    )
    return EmdatFetchResult(
        output_path=output_path,
        record_count=emdat_record_count(raw_response),
        source="file",
    )


def fetch_emdat_records(
    config: PipelineConfig,
    output_path: Path,
    *,
    force: bool = False,
    timeout: int = 30,
) -> EmdatFetchResult:
    if output_path.exists() and not force:
        raise FileExistsError(f"Raw EM-DAT snapshot already exists: {output_path}")

    api_base_url, api_key = validate_emdat_setup(config, output_path)
    response = requests.get(
        api_base_url,
        json={"query": _public_emdat_query(config)},
        headers={"Authorization": api_key},
        timeout=timeout,
    )
    response.raise_for_status()
    raw_response = response.json()

    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(
        json.dumps(raw_response, indent=2, sort_keys=True),
        encoding="utf-8",
    )
    return EmdatFetchResult(
        output_path=output_path,
        record_count=emdat_record_count(raw_response),
        source="api",
    )


def load_cached_emdat_records(cache_path: Path) -> EmdatFetchResult:
    if not cache_path.exists():
        raise FileNotFoundError(f"No EM-DAT raw snapshot found: {cache_path}")

    raw_response = json.loads(cache_path.read_text(encoding="utf-8"))
    return EmdatFetchResult(
        output_path=cache_path,
        record_count=emdat_record_count(raw_response),
        source="cache",
    )


def validate_emdat_setup(config: PipelineConfig, output_path: Path) -> tuple[str, str]:
    api_key = emdat_api_key(config)
    api_base_url = emdat_api_base_url(config)
    if not api_key:
        raise RuntimeError(
            "EM-DAT API setup is missing and no cache can be reused. "
            "Set EMDAT_API_KEY in .env after EM-DAT access is approved. "
            f"The default GraphQL endpoint is {DEFAULT_EMDAT_API_BASE_URL}; "
            f"or run with --offline after creating {output_path}."
        )
    return api_base_url, api_key


def emdat_api_key(config: PipelineConfig) -> str | None:
    provider = config.providers.get("emdat")
    configured_api_key = provider.api_key if provider else None
    return os.getenv("EMDAT_API_KEY") or configured_api_key


def emdat_api_base_url(config: PipelineConfig) -> str:
    provider = config.providers.get("emdat")
    return (
        os.getenv("EMDAT_API_BASE_URL")
        or (provider.api_base_url if provider and provider.api_base_url else None)
        or DEFAULT_EMDAT_API_BASE_URL
    ).rstrip("/")


def emdat_record_count(raw_response: dict) -> int:
    records = (
        raw_response.get("data", {})
        .get("public_emdat", {})
        .get("data", [])
    )
    if isinstance(records, list):
        return len(records)
    return 0


def _read_public_table_file(source_path: Path) -> dict:
    if source_path.suffix.lower() in {".xlsx", ".xls"}:
        frame = pd.read_excel(source_path)
    elif source_path.suffix.lower() == ".csv":
        frame = pd.read_csv(source_path)
    else:
        raise RuntimeError(
            f"Unsupported EM-DAT source file type: {source_path.suffix}. Use .xlsx, .xls, or .csv."
        )

    records = json.loads(frame.where(pd.notnull(frame), None).to_json(orient="records"))
    return {
        "data": {
            "public_emdat": {
                "total_available": len(records),
                "info": {
                    "source": {
                        "type": source_path.suffix.lower().lstrip("."),
                        "path": str(source_path),
                    },
                    "columns": list(frame.columns),
                },
                "data": records,
            }
        }
    }


def _public_emdat_query(config: PipelineConfig) -> str:
    start_year = config.date_range.start[:4]
    end_year = config.date_range.end[:4]
    provider = config.providers.get("emdat")
    query_file = Path(provider.query_file) if provider and provider.query_file else DEFAULT_EMDAT_QUERY_FILE
    template = query_file.read_text(encoding="utf-8")
    return (
        template.replace("{{start_year}}", start_year)
        .replace("{{end_year}}", end_year)
        .strip()
    )
