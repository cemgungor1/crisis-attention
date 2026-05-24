from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml


@dataclass(frozen=True)
class DateRange:
    start: str
    end: str


@dataclass(frozen=True)
class ProviderConfig:
    enabled: bool
    api_base_url: str | None = None
    app_name: str | None = None
    api_key: str | None = None
    query_file: str | None = None


@dataclass(frozen=True)
class FilterConfig:
    countries: list[str]
    disaster_types: list[str]
    min_affected: int | None
    min_deaths: int | None


@dataclass(frozen=True)
class PipelineConfig:
    date_range: DateRange
    providers: dict[str, ProviderConfig]
    filters: FilterConfig


def load_config(path: str | Path) -> PipelineConfig:
    config_path = Path(path)
    raw = yaml.safe_load(config_path.read_text(encoding="utf-8")) or {}

    return PipelineConfig(
        date_range=DateRange(**raw["date_range"]),
        providers={
            name: ProviderConfig(
                enabled=bool(settings.get("enabled", False)),
                api_base_url=settings.get("api_base_url"),
                app_name=settings.get("app_name"),
                api_key=settings.get("api_key"),
                query_file=settings.get("query_file"),
            )
            for name, settings in raw.get("providers", {}).items()
        },
        filters=_load_filters(raw.get("filters", {})),
    )


def _load_filters(raw_filters: dict[str, Any]) -> FilterConfig:
    return FilterConfig(
        countries=list(raw_filters.get("countries") or []),
        disaster_types=list(raw_filters.get("disaster_types") or []),
        min_affected=raw_filters.get("min_affected"),
        min_deaths=raw_filters.get("min_deaths"),
    )
