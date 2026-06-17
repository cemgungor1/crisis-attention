"""End-to-end analysis off the cache (CLAUDE.md §7 ``run_analysis.py``).

Thin orchestration:
1. Load crises (sentinel rows dropped) and ensure the Media Cloud cache exists;
   fetch anything missing.
2. Run decay on every crisis (overall + per outlet group).
3. Run the group tests + OLS regression and write tables.
4. Render Figures 1-4.
5. Write ``outputs/RESULTS_SUMMARY.md``.

Everything regenerates from this one command off the cache.

Run:  python scripts/run_analysis.py
"""

from __future__ import annotations

import sys

from dotenv import load_dotenv

from crisis_attention.analyze import run_analysis
from crisis_attention.halflife_config import SCOPES, load_collections, load_crises
from crisis_attention.mediacloud_fetch import fetch_all, load_cached
from crisis_attention.plots import make_all_figures


def _ensure_cache() -> None:
    crises = load_crises()
    missing = any(
        load_cached(cid, scope) is None
        for cid in crises["id"]
        for scope in SCOPES
    )
    if missing:
        print("Cache incomplete; fetching missing series from Media Cloud...")
        fetch_all(crises, load_collections())


def main() -> int:
    load_dotenv()
    _ensure_cache()
    artifacts = run_analysis()
    make_all_figures(artifacts["master"])
    print(artifacts["summary"])
    print("\nWrote outputs/RESULTS_SUMMARY.md, outputs/tables/, outputs/figures/")
    return 0


if __name__ == "__main__":
    sys.exit(main())
