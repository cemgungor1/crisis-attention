from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Annotated, Any, Literal

import typer
from dotenv import load_dotenv

from crisis_attention.config import PipelineConfig, load_config
from crisis_attention.emdat import (
    cache_emdat_fixture,
    cache_emdat_source_file,
    fetch_emdat_records,
    load_cached_emdat_records,
)
from crisis_attention.reliefweb import (
    fetch_reliefweb_disasters,
    load_cached_reliefweb_disasters,
)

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


@app.command("reliefweb-fetch")
def reliefweb_fetch(
    config: Annotated[
        Path,
        typer.Option(
            "--config",
            "-c",
            help="Path to a pipeline YAML config.",
        ),
    ] = DEFAULT_CONFIG,
    output: Annotated[
        Path,
        typer.Option(
            "--output",
            "-o",
            help="Raw ReliefWeb JSON snapshot path.",
        ),
    ] = Path("data/raw/reliefweb_disasters.json"),
    force: Annotated[
        bool,
        typer.Option("--force", help="Overwrite an existing raw snapshot."),
    ] = False,
    offline: Annotated[
        bool,
        typer.Option("--offline", help="Reuse an existing raw snapshot without API access."),
    ] = False,
    env_file: Annotated[
        Path | None,
        typer.Option(
            "--env-file",
            help="Optional .env file to load before fetching.",
        ),
    ] = None,
) -> None:
    """Fetch ReliefWeb disaster metadata and preserve the raw provider response."""
    if env_file is not None:
        load_dotenv(env_file)
    else:
        load_dotenv()

    pipeline_config = load_config(config)
    try:
        if offline:
            result = load_cached_reliefweb_disasters(output)
            typer.echo(
                f"Loaded {result.record_count} cached ReliefWeb disaster records from {result.output_path}"
            )
            return
        result = fetch_reliefweb_disasters(
            pipeline_config,
            output,
            force=force,
        )
    except (FileExistsError, FileNotFoundError, RuntimeError) as error:
        typer.echo(str(error))
        raise typer.Exit(code=1) from error
    typer.echo(
        f"Fetched {result.record_count} ReliefWeb disaster records to {result.output_path}"
    )


@app.command("emdat-fetch")
def emdat_fetch(
    config: Annotated[
        Path,
        typer.Option(
            "--config",
            "-c",
            help="Path to a pipeline YAML config.",
        ),
    ] = DEFAULT_CONFIG,
    output: Annotated[
        Path,
        typer.Option(
            "--output",
            "-o",
            help="Raw EM-DAT JSON snapshot path.",
        ),
    ] = Path("data/raw/emdat_public.json"),
    fixture: Annotated[
        Path | None,
        typer.Option(
            "--fixture",
            help="Fixture JSON to cache as a raw EM-DAT provider-style response.",
        ),
    ] = None,
    source_file: Annotated[
        Path | None,
        typer.Option(
            "--source-file",
            help="Local EM-DAT public-table export to cache as raw provider records.",
        ),
    ] = None,
    force: Annotated[
        bool,
        typer.Option("--force", help="Overwrite an existing raw snapshot."),
    ] = False,
    offline: Annotated[
        bool,
        typer.Option("--offline", help="Reuse an existing raw snapshot without API access."),
    ] = False,
    env_file: Annotated[
        Path | None,
        typer.Option(
            "--env-file",
            help="Optional .env file to load before fetching.",
        ),
    ] = None,
) -> None:
    """Fetch EM-DAT public records through the GraphQL API contract."""
    if env_file is not None:
        load_dotenv(env_file)
    else:
        load_dotenv()

    pipeline_config = load_config(config)
    try:
        if offline:
            result = load_cached_emdat_records(output)
            typer.echo(f"Loaded {result.record_count} cached EM-DAT records from {result.output_path}")
            return
        if fixture is not None:
            result = cache_emdat_fixture(fixture, output, force=force)
            typer.echo(f"Cached {result.record_count} EM-DAT records to {result.output_path}")
            return
        if source_file is not None:
            result = cache_emdat_source_file(source_file, output, force=force)
            typer.echo(
                f"Cached {result.record_count} EM-DAT records from file to {result.output_path}"
            )
            return
        result = fetch_emdat_records(pipeline_config, output, force=force)
        typer.echo(f"Fetched {result.record_count} EM-DAT records to {result.output_path}")
    except (FileExistsError, FileNotFoundError, RuntimeError) as error:
        typer.echo(str(error))
        raise typer.Exit(code=1) from error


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
        if not os.getenv("EMDAT_API_KEY"):
            warnings.append(
                "Warning: EM-DAT API key is not set; set EMDAT_API_KEY after access is confirmed."
            )
    return warnings
