from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Annotated, Any, Literal

import typer
from dotenv import load_dotenv

from crisis_attention.config import PipelineConfig, load_config

app = typer.Typer(help="Crisis attention event pipeline.")

DEFAULT_CONFIG = Path("configs/default.yaml")


@app.callback()
def main() -> None:
    """Run crisis attention pipeline commands."""


@app.command("config-summary")
def config_summary(
    config: Annotated[
        Path,
        typer.Option(
            "--config",
            "-c",
            help="Path to a pipeline YAML config.",
        ),
    ] = DEFAULT_CONFIG,
    env_file: Annotated[
        Path | None,
        typer.Option(
            "--env-file",
            help="Optional .env file to load before summarizing setup.",
        ),
    ] = None,
    output_format: Annotated[
        Literal["text", "json"],
        typer.Option("--format", help="Output format for the config summary."),
    ] = "text",
) -> None:
    """Load config and environment defaults without fetching provider data."""
    if env_file is not None:
        load_dotenv(env_file)
    else:
        load_dotenv()

    pipeline_config = load_config(config)
    summary = build_summary(pipeline_config)
    if output_format == "json":
        typer.echo(json.dumps(summary, indent=2))
    else:
        typer.echo(render_summary(summary))


def build_summary(config: PipelineConfig) -> dict[str, Any]:
    enabled_providers = [
        name for name, provider in config.providers.items() if provider.enabled
    ]
    return {
        "date_range": {
            "start": config.date_range.start,
            "end": config.date_range.end,
        },
        "enabled_providers": enabled_providers,
        "filters": {
            "countries": config.filters.countries,
            "disaster_types": config.filters.disaster_types,
            "min_affected": config.filters.min_affected,
            "min_deaths": config.filters.min_deaths,
        },
        "warnings": _provider_warnings(config),
    }


def render_summary(summary: dict[str, Any]) -> str:
    filters = summary["filters"]
    lines = [
        f"Date range: {summary['date_range']['start']} to {summary['date_range']['end']}",
        f"Enabled providers: {_format_list(summary['enabled_providers'])}",
        f"Countries: {_format_list(filters['countries'])}",
        f"Disaster types: {_format_list(filters['disaster_types'])}",
        f"Minimum affected: {_format_threshold(filters['min_affected'])}",
        f"Minimum deaths: {_format_threshold(filters['min_deaths'])}",
    ]
    lines.extend(summary["warnings"])
    return "\n".join(lines)


def _format_list(values: list[str]) -> str:
    if not values:
        return "no filtering"
    return ", ".join(values)


def _format_threshold(value: int | None) -> str:
    if value is None:
        return "no threshold"
    return str(value)


def _provider_warnings(config: PipelineConfig) -> list[str]:
    warnings: list[str] = []
    if config.providers.get("reliefweb") and config.providers["reliefweb"].enabled:
        if not os.getenv("RELIEFWEB_APP_NAME"):
            warnings.append(
                "Warning: ReliefWeb app name is not set; set RELIEFWEB_APP_NAME for provider requests."
            )
    if config.providers.get("emdat") and config.providers["emdat"].enabled:
        if not os.getenv("EMDAT_USERNAME") or not os.getenv("EMDAT_PASSWORD"):
            warnings.append(
                "Warning: EM-DAT credentials are not set; set EMDAT_USERNAME and EMDAT_PASSWORD after access is confirmed."
            )
    return warnings
