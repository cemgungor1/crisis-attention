"""Media Cloud (primary) + GDELT (optional fallback) coverage pulls with cache.

Single responsibility: for each crisis, pull daily story counts over the
post-onset window from Media Cloud for three scopes (overall / western /
nonwestern), normalise to a tidy ``[date, count, ratio, total_count]`` frame, and
cache one parquet per crisis/scope so the rate-limited API is never hit twice
for the same data (CLAUDE.md §6 ``fetch.py``).
"""

from __future__ import annotations

import datetime as dt
import time
from dataclasses import dataclass

import pandas as pd
from tqdm import tqdm

from crisis_attention.halflife_config import (
    FETCH_RETRIES,
    GDELT_CACHE_DIR,
    POLITE_SLEEP_S,
    POST_ONSET_WINDOW_DAYS,
    RAW_CACHE_DIR,
    SCOPES,
    CollectionGroups,
    media_cloud_token,
)

TIDY_COLUMNS = ["date", "count", "ratio", "total_count"]


@dataclass(frozen=True)
class FetchSummaryRow:
    id: str
    scope: str
    rows: int
    peak_date: str
    peak_count: float


def make_search_api(token: str | None = None):
    """Construct a Media Cloud SearchApi, resolving the token from env if needed."""
    import mediacloud.api

    resolved = token or media_cloud_token()
    if not resolved:
        raise RuntimeError(
            "MEDIA_CLOUD_TOKEN is not set. Add it to .env (see .env.example) "
            "before fetching, or run with offline/cached data."
        )
    return mediacloud.api.SearchApi(resolved)


def cache_path(crisis_id: str, scope: str):
    return RAW_CACHE_DIR / f"{crisis_id}_{scope}.parquet"


def window_bounds(onset_date: dt.date) -> tuple[dt.date, dt.date]:
    """Post-onset analysis window: [onset, onset + POST_ONSET_WINDOW_DAYS]."""
    return onset_date, onset_date + dt.timedelta(days=POST_ONSET_WINDOW_DAYS)


def _to_tidy(rows: list[dict]) -> pd.DataFrame:
    if not rows:
        return pd.DataFrame(columns=TIDY_COLUMNS)
    frame = pd.DataFrame(rows)
    for col in ("count", "ratio", "total_count"):
        if col not in frame.columns:
            frame[col] = 0.0
    frame["date"] = pd.to_datetime(frame["date"])
    return frame[TIDY_COLUMNS].sort_values("date").reset_index(drop=True)


def load_cached(crisis_id: str, scope: str) -> pd.DataFrame | None:
    path = cache_path(crisis_id, scope)
    if path.exists():
        return pd.read_parquet(path)
    return None


def _story_count_over_time(mc, query, start, end, collection_ids) -> list[dict]:
    """Call Media Cloud with one retry + polite sleep (CLAUDE.md §6)."""
    last_error: Exception | None = None
    for attempt in range(FETCH_RETRIES + 1):
        try:
            return mc.story_count_over_time(
                query, start, end, collection_ids=collection_ids
            )
        except Exception as error:  # noqa: BLE001 - surface after retry
            last_error = error
            time.sleep(POLITE_SLEEP_S * (attempt + 1))
    raise RuntimeError(f"Media Cloud query failed after retry: {last_error}")


def fetch_crisis(
    crisis_row,
    groups: CollectionGroups,
    *,
    mc=None,
    force: bool = False,
) -> dict[str, pd.DataFrame]:
    """Fetch (or load cached) overall/western/nonwestern series for one crisis."""
    crisis_id = crisis_row["id"]
    query = crisis_row["query"]
    start, end = window_bounds(crisis_row["onset_date"])

    frames: dict[str, pd.DataFrame] = {}
    for scope in SCOPES:
        if not force:
            cached = load_cached(crisis_id, scope)
            if cached is not None:
                frames[scope] = cached
                continue
        if mc is None:
            mc = make_search_api()
        collection_ids = groups.ids_for_scope(scope)
        rows = _story_count_over_time(mc, query, start, end, collection_ids)
        frame = _to_tidy(rows)
        RAW_CACHE_DIR.mkdir(parents=True, exist_ok=True)
        frame.to_parquet(cache_path(crisis_id, scope), index=False)
        frames[scope] = frame
        time.sleep(POLITE_SLEEP_S)
    return frames


def _summary_row(crisis_id: str, scope: str, frame: pd.DataFrame) -> FetchSummaryRow:
    if frame.empty or frame["count"].max() <= 0:
        return FetchSummaryRow(crisis_id, scope, len(frame), "-", 0.0)
    peak = frame.loc[frame["count"].idxmax()]
    peak_date = pd.Timestamp(peak["date"]).date().isoformat()
    return FetchSummaryRow(crisis_id, scope, len(frame), peak_date, float(peak["count"]))


def fetch_all(
    crises: pd.DataFrame,
    groups: CollectionGroups,
    *,
    force: bool = False,
) -> pd.DataFrame:
    """Populate the cache for every crisis/scope; return a summary DataFrame."""
    mc = None
    summary: list[FetchSummaryRow] = []
    for _, crisis_row in tqdm(
        crises.iterrows(), total=len(crises), desc="Media Cloud fetch"
    ):
        try:
            frames = fetch_crisis(crisis_row, groups, mc=mc, force=force)
            if mc is None and any(
                load_cached(crisis_row["id"], s) is None for s in SCOPES
            ):
                mc = make_search_api()
        except Exception as error:  # noqa: BLE001 - log and continue (CLAUDE.md §8)
            tqdm.write(f"[WARN] {crisis_row['id']} failed: {error}")
            continue
        for scope in SCOPES:
            summary.append(_summary_row(crisis_row["id"], scope, frames[scope]))
    return pd.DataFrame([s.__dict__ for s in summary])


# --- Optional GDELT robustness source (CLAUDE.md §6/§9) -----------------------

def gdelt_cache_path(crisis_id: str):
    return GDELT_CACHE_DIR / f"{crisis_id}_gdelt.parquet"


def fetch_gdelt(crisis_row, *, force: bool = False) -> pd.DataFrame:
    """Pull a GDELT raw-volume timeline for one crisis (keyless robustness source).

    Uses gdeltdoc ``timelinevolraw`` over the same post-onset window. Cached
    separately from the Media Cloud pulls. Only used for triangulation or when a
    Media Cloud curve looks broken (CLAUDE.md §9).
    """
    crisis_id = crisis_row["id"]
    path = gdelt_cache_path(crisis_id)
    if path.exists() and not force:
        return pd.read_parquet(path)

    from gdeltdoc import Filters, GdeltDoc

    start, end = window_bounds(crisis_row["onset_date"])
    filters = Filters(
        keyword=None,
        start_date=start.isoformat(),
        end_date=end.isoformat(),
        # gdeltdoc accepts a raw query string via `keyword`; pass the Solr-style
        # OR string which both providers understand (CLAUDE.md §4).
    )
    # gdeltdoc's Filters does not take a free query, so set it directly.
    filters.query_params.append(f"query={crisis_row['query']}")
    gd = GdeltDoc()
    raw = gd.timeline_search("timelinevolraw", filters)
    frame = _normalise_gdelt(raw)
    GDELT_CACHE_DIR.mkdir(parents=True, exist_ok=True)
    frame.to_parquet(path, index=False)
    return frame


def _normalise_gdelt(raw: pd.DataFrame) -> pd.DataFrame:
    if raw is None or raw.empty:
        return pd.DataFrame(columns=["date", "count"])
    frame = raw.copy()
    value_col = next(
        (c for c in frame.columns if c.lower() not in {"datetime", "date"}),
        frame.columns[-1],
    )
    date_col = "datetime" if "datetime" in frame.columns else frame.columns[0]
    frame = frame.rename(columns={date_col: "date", value_col: "count"})
    frame["date"] = pd.to_datetime(frame["date"])
    return frame[["date", "count"]].sort_values("date").reset_index(drop=True)
