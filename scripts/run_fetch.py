"""Populate the Media Cloud cache for every crisis (CLAUDE.md §6 ``run_fetch.py``).

Thin orchestration: load the seed tables, pull overall/western/nonwestern daily
coverage for each crisis to ``data/raw/mediacloud/``, and print a summary table
(crisis | scope | rows | peak date | peak count). Re-running is cheap because
cached series are never re-fetched. Pass ``--force`` to re-pull.

Run:  python scripts/run_fetch.py [--force]
"""

from __future__ import annotations

import sys

from dotenv import load_dotenv

from crisis_attention.halflife_config import PROCESSED_DIR, load_collections, load_crises
from crisis_attention.mediacloud_fetch import fetch_all


def main() -> int:
    load_dotenv()
    force = "--force" in sys.argv
    crises = load_crises()
    groups = load_collections()
    summary = fetch_all(crises, groups, force=force)
    print(summary.to_string(index=False))
    PROCESSED_DIR.mkdir(parents=True, exist_ok=True)
    summary.to_csv(PROCESSED_DIR / "fetch_summary.csv", index=False)
    print(f"\nCached {len(summary)} crisis/scope series.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
