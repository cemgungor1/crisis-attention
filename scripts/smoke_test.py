"""Step 0 smoke test (CLAUDE.md §1).

Confirms Media Cloud auth + a historical story_count_over_time query works before
anything else is built or run. Pass condition: a non-empty list of daily rows,
each with `date`, `count` (raw stories) and `ratio` (normalized attention share),
spanning Feb-Mar 2023.

Run:  python scripts/smoke_test.py
The token is read from the MEDIA_CLOUD_TOKEN env var (loaded from .env); it is
never hardcoded.
"""

from __future__ import annotations

import datetime as dt
import os
import sys

import mediacloud.api
from dotenv import load_dotenv

US_NATIONAL = 34412234  # confirmed US National collection ID


def main() -> int:
    load_dotenv()
    token = os.environ.get("MEDIA_CLOUD_TOKEN")
    if not token:
        print("MEDIA_CLOUD_TOKEN is not set. Add it to .env (see .env.example).")
        return 1

    mc = mediacloud.api.SearchApi(token)
    res = mc.story_count_over_time(
        "earthquake",
        dt.date(2023, 2, 1),
        dt.date(2023, 3, 15),
        collection_ids=[US_NATIONAL],
    )

    print(res[:3])
    print("rows:", len(res))

    if not res or not all(k in res[0] for k in ("date", "count", "ratio")):
        print("SMOKE TEST FAILED: empty or malformed response.")
        return 1
    print("SMOKE TEST PASSED: Media Cloud auth + historical query OK.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
