"""Constants, paths, and seed-table loaders for the crisis half-life study.

Single responsibility: resolve where things live on disk and load the two
hand-curated seed tables (crises and Western/non-Western collection groups),
plus the tunable pull/fit settings. Mirrors CLAUDE.md ``src/config.py`` but fits
the installed ``crisis_attention`` package layout and the repo's
``MEDIA_CLOUD_TOKEN`` env var (not ``MC_API_KEY``).
"""

from __future__ import annotations

import os
import warnings
from dataclasses import dataclass, field
from pathlib import Path

import pandas as pd
from dotenv import load_dotenv

# --- Paths --------------------------------------------------------------------
PROJECT_ROOT = Path(__file__).resolve().parents[2]
DATA_MANUAL = PROJECT_ROOT / "data" / "manual"
RAW_CACHE_DIR = PROJECT_ROOT / "data" / "raw" / "mediacloud"
GDELT_CACHE_DIR = PROJECT_ROOT / "data" / "raw" / "gdelt"
PROCESSED_DIR = PROJECT_ROOT / "data" / "processed"
OUTPUTS_DIR = PROJECT_ROOT / "outputs"
FIGURES_DIR = OUTPUTS_DIR / "figures"
TABLES_DIR = OUTPUTS_DIR / "tables"

CRISES_CSV = DATA_MANUAL / "crises.csv"
COLLECTIONS_CSV = DATA_MANUAL / "collections.csv"
EMDAT_XLSX = PROJECT_ROOT / "data" / "raw" / "emdat-2020_2026.xlsx"

# --- Pull settings (CLAUDE.md §6) --------------------------------------------
POST_ONSET_WINDOW_DAYS = 120
POLITE_SLEEP_S = 1.5
FETCH_RETRIES = 1

# --- Decay / fit settings (CLAUDE.md §6 decay) -------------------------------
SMOOTH_WINDOW_DAYS = 3
MIN_FIT_R2 = 0.5
EMPIRICAL_HALF_CONSECUTIVE_DAYS = 2

# Sentinel markers the loader must drop (CLAUDE.md §4).
_SENTINEL_QUERY = "REMOVE THIS ROW"
_SENTINEL_COUNTRY = "XX"

SCOPES = ("overall", "western", "nonwestern")


@dataclass(frozen=True)
class CollectionGroups:
    """Resolved Media Cloud national-collection IDs grouped by outlet origin."""

    western: list[int] = field(default_factory=list)
    non_western: list[int] = field(default_factory=list)

    @property
    def all_ids(self) -> list[int]:
        return [*self.western, *self.non_western]

    def ids_for_scope(self, scope: str) -> list[int]:
        if scope == "overall":
            return self.all_ids
        if scope == "western":
            return self.western
        if scope == "nonwestern":
            return self.non_western
        raise ValueError(f"Unknown scope: {scope!r}. Expected one of {SCOPES}.")


def media_cloud_token() -> str | None:
    """Return the Media Cloud API token from the environment (loads .env first)."""
    load_dotenv()
    return os.getenv("MEDIA_CLOUD_TOKEN")


def load_crises(path: str | Path = CRISES_CSV) -> pd.DataFrame:
    """Load the crisis seed table, dropping the sentinel/placeholder rows.

    Drops any row whose ``query`` equals the sentinel string or whose
    ``country`` is ``XX`` (CLAUDE.md §4), which doubles as a cleaning self-check.
    """
    frame = pd.read_csv(path, dtype=str)
    frame.columns = [c.strip() for c in frame.columns]
    keep = ~(
        (frame["query"].str.strip() == _SENTINEL_QUERY)
        | (frame["country"].str.strip() == _SENTINEL_COUNTRY)
    )
    cleaned = frame.loc[keep].reset_index(drop=True)
    cleaned["deaths_approx"] = pd.to_numeric(cleaned["deaths_approx"], errors="coerce")
    cleaned["onset_date"] = pd.to_datetime(cleaned["onset_date"]).dt.date
    return cleaned


def load_collections(path: str | Path = COLLECTIONS_CSV) -> CollectionGroups:
    """Load collection IDs grouped Western / non-Western, dropping blank rows.

    A blank ``collection_id`` is skipped with a warning so the pipeline still
    runs while IDs are being resolved (CLAUDE.md §5).
    """
    frame = pd.read_csv(path, dtype=str, keep_default_na=False)
    frame.columns = [c.strip() for c in frame.columns]
    western: list[int] = []
    non_western: list[int] = []
    for _, row in frame.iterrows():
        raw_id = (row.get("collection_id") or "").strip()
        group = (row.get("group") or "").strip()
        country = (row.get("country") or "").strip()
        if not raw_id:
            warnings.warn(
                f"Skipping collection with blank id: group={group!r} country={country!r}",
                stacklevel=2,
            )
            continue
        cid = int(raw_id)
        if group == "western":
            western.append(cid)
        elif group == "non_western":
            non_western.append(cid)
        else:
            warnings.warn(
                f"Unknown collection group {group!r} for {country!r}; skipping.",
                stacklevel=2,
            )
    return CollectionGroups(western=western, non_western=non_western)
