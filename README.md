# Crisis Attention

Python pipeline for collecting humanitarian crisis event data for crisis-attention research. It currently supports ReliefWeb disaster metadata and EM-DAT public records, with YAML-based configuration and raw provider snapshots saved under `data/raw/`.

## Setup

Requires Python 3.11 or newer.

```bash
python -m venv .venv
source .venv/bin/activate
python -m pip install -e ".[test]"
```

Optional provider credentials can be configured by copying `.env.example` to `.env`:

```bash
cp .env.example .env
```

ReliefWeb can run without credentials, but `RELIEFWEB_APP_NAME` should be set for provider requests. EM-DAT requires an approved API key when fetching from the API.

## Usage

Show the active configuration:

```bash
crisis-attention config-summary
```

Fetch ReliefWeb disaster records:

```bash
crisis-attention reliefweb-fetch --output data/raw/reliefweb_disasters.json
```

Fetch or cache EM-DAT records:

```bash
crisis-attention emdat-fetch --output data/raw/emdat_public.json
crisis-attention emdat-fetch --source-file path/to/emdat_export.xlsx --output data/raw/emdat_public.json
```

Use `--offline` to read an existing raw snapshot instead of calling a provider, and `--force` to overwrite an existing output file.

## Configuration

The default pipeline settings live in `configs/default.yaml`. The config controls:

- date range
- enabled providers
- provider API URLs and credential overrides
- country, disaster type, affected-count, and death-count filters

Empty list filters mean no filtering. `null` threshold filters mean no threshold.

## Tests

Run the test suite with:

```bash
pytest
```

## Next Processes

1. Prepare datasets and combine
2. Connect events to news data
3. Start analysis