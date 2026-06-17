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

## The Half-Life of a Crisis (Media Cloud study)

The analysis pipeline measures the temporal decay of international news attention
to humanitarian crises. For ~15 crises since 2017 it pulls daily coverage from
**Media Cloud**, finds each crisis's coverage peak, fits an exponential decay to
the post-peak curve to get a **half-life** (days), and compares half-lives across
crisis type (disaster vs. conflict) and outlet origin (Western vs. non-Western),
with EM-DAT severity and geographic proximity as regression moderators.

### Setup

Add your Media Cloud token to `.env`:

```bash
MEDIA_CLOUD_TOKEN=your_token_here
```

Seed tables live under `data/manual/` and are version-controlled:

- `crises.csv` — the hand-curated crisis table (id, type, country, onset, query).
- `collections.csv` — Western / non-Western national collection IDs.

### Run

```bash
# Step 0: confirm Media Cloud auth + a historical query work.
crisis-attention mediacloud-smoke

# Pull daily coverage (overall/western/nonwestern) for every crisis to cache.
crisis-attention mediacloud-fetch          # add --force to re-pull

# Decay fits + stats + regression + figures + RESULTS_SUMMARY.md (off the cache).
crisis-attention halflife-analyze
```

Or run the thin scripts directly: `python scripts/run_fetch.py` then
`python scripts/run_analysis.py` (the latter auto-fetches anything missing).

### Outputs

- `data/raw/mediacloud/{id}_{scope}.parquet` — cached daily series (never re-pulled).
- `outputs/figures/` — Figures 1–4 (PNG 300 dpi + PDF).
- `outputs/tables/` — master table, half-life table, group tests, OLS models (CSV + LaTeX).
- `outputs/RESULTS_SUMMARY.md` — human-readable digest with H1–H4 verdicts.

The pipeline caches every Media Cloud call (≈3 per crisis) so the whole analysis
regenerates from the cache without re-hitting the rate-limited API. EM-DAT
severity is verified against `data/raw/emdat-2020_2026.xlsx`; GDELT is available
as an optional keyless robustness source (`fetch_gdelt`).

## Tests

Run the test suite with:

```bash
pytest
```