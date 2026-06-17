# CLAUDE.md — Build Spec: "The Half-Life of a Crisis"

> Measuring the temporal decay of international news attention to humanitarian
> disasters, using the **Media Cloud API v4** (primary; requires an API key the
> team already has) with the keyless **GDELT DOC 2.0 API** as an optional
> robustness/triangulation source. This file is the complete build instruction
> set for Claude Code. Read it top to bottom, then build the repo in the order
> given. **Do Step 0 (smoke test) before anything else.**

---

## 0. What we're building (one paragraph)

For a fixed set of ~15 humanitarian crises since 2017, we pull the daily volume
of news coverage from Media Cloud (story counts + normalized attention ratio),
find each crisis's coverage **peak**, fit an
**exponential decay** to the post-peak curve to get a **half-life** (days), and
then compare half-lives across (a) crisis **type** (natural disaster vs. armed
conflict) and (b) **outlet origin** (Western vs. non-Western), with **severity**
and **geographic proximity** as secondary regression moderators. Output is a set
of figures + tables + a results summary that drop straight into an ACM paper.

The phenomenon measured is decay of **attention**, anchored to the coverage
**peak** — NOT resolution of the underlying event. This is deliberate: it means
we never need to know when a war or disaster "ended," only when attention to it
crested and how fast it fell.

---

## 1. Step 0 — SMOKE TEST FIRST (do not skip)

Before building anything, confirm Media Cloud auth + a historical query works.
Put the key in an env var (`export MC_API_KEY=...`) — never hardcode it.
Create and run `scripts/smoke_test.py`:

```python
import os, datetime as dt
import mediacloud.api

US_NATIONAL = 34412234  # confirmed US National collection ID
mc = mediacloud.api.SearchApi(os.environ["MC_API_KEY"])

# story_count_over_time returns a list of dicts: date, total_count, count, ratio
res = mc.story_count_over_time(
    "earthquake",
    dt.date(2023, 2, 1),
    dt.date(2023, 3, 15),
    collection_ids=[US_NATIONAL],
)
print(res[:3])
print("rows:", len(res))
```

**Pass condition:** a non-empty list of daily rows, each with `date`, `count`
(raw stories) and `ratio` (normalized attention share), spanning Feb–Mar 2023.
If this works, the whole project is viable — proceed.
If it errors on auth, the key/env var is wrong. If it returns empty for 2023,
the collection's archive may not reach that far back — try a different collection
or fall back to GDELT for that crisis (see §9). Also confirm the GDELT fallback
works once, so it's ready if needed.

---

## 2. Tech stack & setup

- Python 3.11+
- `pip install mediacloud gdeltdoc pandas numpy scipy matplotlib statsmodels geopy tqdm python-dotenv`
- `mediacloud` is the official v4 client (`mediacloud.api.SearchApi` / `DirectoryApi`). Primary source.
- `gdeltdoc` is the keyless GDELT 2.0 DOC client. Optional robustness source only.
- **Auth:** Media Cloud needs an API key. Load it from the `MC_API_KEY` env var
  via `python-dotenv` (`.env` file, git-ignored). Never commit or hardcode the key.
- **Rate limits:** Media Cloud caps API calls per rolling 7-day window, so be
  frugal — our design uses ~3 calls per crisis (see §6), well within limits, and
  everything is cached to disk so we never repeat a call.

Create a venv, install, freeze to `requirements.txt`, and add `.env` + `data/raw_cache/`
to `.gitignore`.

---

## 3. Repository structure

```
crisis-halflife/
├── CLAUDE.md                  # this file
├── requirements.txt
├── data/
│   ├── crises.csv             # SEED — hand-curated crisis table (§4)
│   ├── collections.csv        # Western / non-Western national collection IDs (§5)
│   └── raw_cache/             # cached count-over-time pulls (parquet per crisis/group)
├── src/
│   ├── config.py              # constants, paths, the Western/non-Western collection ID groups
│   ├── fetch.py               # Media Cloud (primary) + GDELT (fallback) pulls + disk cache
│   ├── decay.py               # peak detection + exponential fit + half-lives
│   ├── classify.py            # run decay per outlet group (Western / non-Western)
│   ├── geo.py                 # great-circle proximity
│   ├── analyze.py             # group comparisons + OLS regression
│   └── plots.py               # all figures
├── scripts/
│   ├── smoke_test.py          # Step 0
│   ├── run_fetch.py           # pull all crises -> cache
│   └── run_analysis.py        # end-to-end: load cache -> stats -> figures/tables
├── outputs/
│   ├── figures/               # PNG/PDF for the paper
│   └── tables/                # CSV + LaTeX tables
└── README.md
```

---

## 4. The crisis dataset (`data/crises.csv`)

This is the heart of the study. Write exactly this seed file. **All severity
figures are approximate placeholders — the user must verify each against EM-DAT
or ReliefWeb before the final paper and update the numbers.** Dates are onset
(first day of the event). `query` is a boolean keyword string. Media Cloud uses
Solr-style syntax: `"exact phrase"`, `OR`, `AND`, `NOT`, and proximity
`"word1 word2"~10`. The OR'd quoted phrases below work in both Media Cloud and
GDELT, so the same query column drives either source.

```csv
id,name,type,country,onset_date,deaths_approx,query
tr_syr_quake_2023,Turkey-Syria earthquake,disaster,TR,2023-02-06,55000,"\"Turkey earthquake\" OR \"Turkiye earthquake\" OR \"Kahramanmaras earthquake\" OR \"Syria earthquake\""
morocco_quake_2023,Morocco earthquake,disaster,MA,2023-09-08,2900,"\"Morocco earthquake\" OR \"Marrakech earthquake\" OR \"Marrakesh earthquake\""
libya_floods_2023,Libya Derna floods,disaster,LY,2023-09-10,11000,"\"Libya floods\" OR \"Derna flood\" OR \"Storm Daniel Libya\""
herat_quake_2023,Afghanistan Herat earthquake,disaster,AF,2023-10-07,1500,"\"Herat earthquake\" OR \"Afghanistan earthquake\""
sulawesi_2018,Sulawesi earthquake tsunami,disaster,ID,2018-09-28,4300,"\"Sulawesi earthquake\" OR \"Palu tsunami\" OR \"Indonesia tsunami\""
haiti_quake_2021,Haiti earthquake 2021,disaster,HT,2021-08-14,2200,"\"Haiti earthquake\""
idai_2019,Cyclone Idai,disaster,MZ,2019-03-14,1300,"\"Cyclone Idai\" OR \"Mozambique cyclone\""
pakistan_floods_2022,Pakistan floods 2022,disaster,PK,2022-08-25,1700,"\"Pakistan floods\" OR \"Pakistan flooding\""
libya_morocco_buffer,PLACEHOLDER_REMOVE,disaster,XX,2020-01-01,0,"REMOVE THIS ROW"
ukraine_2022,Russia invasion of Ukraine,conflict,UA,2022-02-24,0,"\"Ukraine war\" OR \"Russia invasion Ukraine\" OR \"war in Ukraine\""
gaza_2023,Israel-Gaza war,conflict,PS,2023-10-07,0,"\"Gaza war\" OR \"Israel Gaza\" OR \"Israel Hamas war\""
sudan_2023,Sudan civil war,conflict,SD,2023-04-15,0,"\"Sudan war\" OR \"Sudan conflict\" OR \"Sudan fighting\" OR \"RSF Sudan\""
tigray_2020,Tigray war,conflict,ET,2020-11-04,0,"\"Tigray war\" OR \"Tigray conflict\" OR \"Ethiopia Tigray\""
myanmar_coup_2021,Myanmar coup,conflict,MM,2021-02-01,0,"\"Myanmar coup\" OR \"Myanmar military coup\" OR \"Myanmar protests\""
nagorno_2020,Nagorno-Karabakh war 2020,conflict,AZ,2020-09-27,0,"\"Nagorno-Karabakh\" OR \"Armenia Azerbaijan war\""
rohingya_2017,Rohingya crisis,conflict,MM,2017-08-25,0,"\"Rohingya crisis\" OR \"Rohingya refugees\" OR \"Rohingya Myanmar\""
```

> NOTE: the `libya_morocco_buffer` row is a deliberate sentinel — your loader
> must drop any row whose `query` == "REMOVE THIS ROW" or `country` == "XX".
> This verifies the cleaning step works. After confirming, the user can delete it.

Notes for the build:
- Conflict `deaths_approx` left 0 because totals are contested/ongoing; for
  conflicts, use a proxy severity (e.g., displaced population) OR drop conflicts
  from the severity regression and note it. Flag this to the user.
- Queries should be *recall-balanced*: too narrow misses coverage, too broad
  catches noise. Keep 2–4 OR'd phrases each.

---

## 5. Western / non-Western collections (`data/collections.csv`)

This is the cleanest part of the Media Cloud upgrade: instead of *inferring*
outlet country, we query curated **national collections** and group them. Put the
frozen list in the paper appendix for reproducibility.

**Confirmed collection IDs** (verified): US National = `34412234`,
UK National = `34412476`, India National = `34412118`.

**Resolve the rest, don't guess.** Collection IDs must be exact — a wrong ID
silently returns the wrong country's data. Use the Media Cloud directory to look
up the national collection for each country you want, then freeze the IDs into
`data/collections.csv`. Two ways to resolve them:
- Programmatically: `mediacloud.api.DirectoryApi(MC_API_KEY)` → search collections
  by name (e.g. "Germany - National") and read the `id`.
- Manually: browse the directory at search.mediacloud.org and copy the collection IDs.

Write `data/collections.csv` in this shape (fill in the IDs you resolve; the
three confirmed ones are pre-filled):

```csv
group,country,collection_id
western,United States,34412234
western,United Kingdom,34412476
western,Canada,
western,Australia,
western,Germany,
western,France,
western,Netherlands,
non_western,India,34412118
non_western,Nigeria,
non_western,Kenya,
non_western,South Africa,
non_western,Indonesia,
non_western,Brazil,
non_western,Mexico,
```

Aim for ~6–10 collections per group, balanced. A `collection_id` left blank is
skipped with a warning (so the pipeline still runs while you finish resolving IDs),
but the final paper should have every row filled. Log which IDs were used.

---

## 6. Module specs

### `src/config.py`
Paths, loading of `MC_API_KEY` from env, the Western/non-Western collection-ID
groups (loaded from `data/collections.csv`, blanks dropped), pull settings
(post-onset window length = **120 days**, polite sleep between calls = **1.5s**),
and the minimum-fit thresholds (see decay).

### `src/fetch.py`
Primary source = Media Cloud (`mediacloud.api.SearchApi`). For each crisis, run
`story_count_over_time(query, start_date, end_date, collection_ids=...)` three times:
1. **Overall** — collection_ids = ALL collections (Western + non-Western combined).
   The returned `count` per day → raw decay curve; `ratio` → normalized attention.
2. **Western** — collection_ids = the Western group list.
3. **Non-Western** — collection_ids = the non-Western group list.

That's 3 calls per crisis (~45 total — far under the rate limit). Normalize each
result into a tidy DataFrame `[date, count, ratio]` and cache to
`data/raw_cache/{id}_{scope}.parquet` where scope ∈ {overall, western, nonwestern}.
**Always read from cache if present** — never re-hit the API for cached data.
Wrap calls in try/except with one retry and a sleep; use `tqdm` for progress.

Optional GDELT robustness: a `fetch_gdelt(crisis)` helper using
`gdeltdoc` `timelinevolraw` over the same window, cached separately. Only called
if a Media Cloud curve looks broken or for the triangulation figure — not part of
the main path.

`run_fetch.py` iterates all crises and fills the cache. Print a summary table:
crisis | scope | rows | peak date | peak count.

### `src/decay.py`
Core analysis. For one crisis's daily series `(day_index, volume)`:
1. **Peak detection:** smooth with a 3-day rolling mean, take the global argmax →
   `peak_day`. (For multi-peak conflicts this picks the largest spike; that's
   intended. Record `n_local_peaks` above 50% of global peak as a multi-peak flag.)
2. **Post-peak slice:** keep `t >= peak_day`, re-index `t' = day - peak_day`.
3. **Exponential fit:** fit `V(t') = V0 * exp(-lambda * t')` via
   `scipy.optimize.curve_fit` on the post-peak slice (fit in log space or with
   `p0=[peak_value, 0.1]`). Compute `half_life_fit = ln(2)/lambda` and the fit R².
4. **Empirical half-life:** smallest `t'` at which volume first stays `< 0.5 *
   peak_value` (and stays below for ≥2 consecutive days, to avoid single-day dips).
   Call it `half_life_emp`.
5. Return a record: id, type, peak_date, peak_value, lambda, half_life_fit,
   r2, half_life_emp, n_local_peaks.

Quality rule: if `r2 < 0.5`, mark `fit_ok = False` and prefer `half_life_emp`
for that crisis in the analysis. Report both columns regardless.

### `src/classify.py`
Outlet origin is resolved at query time via collection groups (in fetch), so this
module just loads the cached `{id}_western.parquet` and `{id}_nonwestern.parquet`
series and runs the **same decay routine** (`src/decay.py`) on each, yielding a
half-life per crisis per outlet group → the Western vs. non-Western comparison.
Fit on the `count` column; keep `ratio` available for normalized plots.

### `src/geo.py`
`proximity(crisis_country, outlet_country)` = great-circle distance (km) between
country centroids (`geopy` + a small hardcoded centroid lookup for the countries
involved, or the `country_converter`/a static dict — keep it simple). For the
regression, use distance from the crisis country to a reference Western centroid
(e.g., centroid of Western Europe) as `log_proximity`.

### `src/analyze.py`
1. Assemble a master dataframe: one row per crisis with type, log_severity,
   log_proximity, half_life_fit, half_life_emp, and the per-group half-lives.
2. **Group comparisons** (Mann–Whitney U, `scipy.stats.mannwhitneyu`):
   - disaster vs. conflict half-life
   - western vs. non-western half-life (paired across crises — use Wilcoxon
     signed-rank since each crisis has both)
3. **OLS regression** (`statsmodels`):
   `half_life ~ C(type) + log_severity + log_proximity` over crises;
   a second model adding outlet group on the long (crisis × group) form.
4. Write all numeric results to `outputs/tables/` as CSV **and** LaTeX
   (`df.to_latex`). Print a plain-English summary of each test (direction,
   effect size, p-value, with a caveat about small N).

### `src/plots.py`
Generate, save to `outputs/figures/` as both PNG (300 dpi) and PDF:
- **Fig 1 — example decay curves:** 2 disasters + 2 conflicts, raw points +
  fitted exponential + marked half-life. The paper's hero figure.
- **Fig 2 — half-life by type:** boxplot/strip, disaster vs conflict.
- **Fig 3 — Western vs non-Western:** paired/slope chart, one line per crisis.
- **Fig 4 — severity/proximity scatter:** half-life vs log_severity colored by
  type, and vs log_proximity.
Use a clean consistent style; no chartjunk; label axes in days.

---

## 7. End-to-end run

`scripts/run_analysis.py` should:
1. Load crises.csv (drop sentinel rows), ensure cache is populated (call fetch if not).
2. Run decay on every crisis (overall + per outlet group).
3. Run analyze (stats + tables).
4. Run plots.
5. Write `outputs/RESULTS_SUMMARY.md` — a human-readable digest: the half-life
   table, each test's result in one sentence, and which hypotheses (H1–H4 below)
   were supported. This is what the user reads to write the Results section.

---

## 8. Expected findings (use to sanity-check, NOT to fabricate)

These are the directional hypotheses. If results contradict them, report the
real result — a surprise is a finding.
- **H1:** disasters have shorter half-lives than conflicts.
- **H2:** Western outlets show longer half-lives for geopolitically proximate
  crises (Ukraine, Turkey); non-Western/distant crises (Sudan, Libya) decay
  faster in Western outlets.
- **H3:** severity (log deaths) is a weak, noisy predictor of half-life.
- **H4:** proximity predicts half-life better than severity.

If a crisis produces a garbage fit (flat series, no clear peak, API gap), log it,
exclude it from stats, and list it as a limitation — do not silently drop it.

---

## 9. Fallbacks (only if something fails)

**If Media Cloud auth fails:** the `MC_API_KEY` env var is missing/wrong. Fix the
key before anything else — the whole primary path depends on it.

**If a specific crisis returns sparse/empty Media Cloud data** (a collection's
archive may not reach a given date, or coverage is thin): fall back to the keyless
**GDELT** `fetch_gdelt` helper for that crisis's curve, and note the source per
crisis in the master table. GDELT timeline modes reach back to Jan 1 2017, so it
covers any gap in our 2017+ sample.

**If recent-end data looks truncated:** Media Cloud ingests stories with some lag,
so the most recent days/weeks can be incomplete. All crises in our sample are
months old, so this should not bite — but if a 2025 crisis is added later, check
the tail and trim incomplete trailing days.

**If you want the triangulation contribution:** pull both Media Cloud and GDELT
for 2–3 crises and overlay the normalized curves in one figure — cheap, and it
directly supports the proposal's "combining sources" contribution.

---

## 10. Acceptance criteria (definition of done)

- [ ] Step 0 smoke test passes (Media Cloud auth + 2023 query returns daily rows).
- [ ] All non-sentinel crises have cached overall + western + nonwestern pulls.
- [ ] `decay.py` returns a half-life (fit + empirical) and R² for every crisis.
- [ ] Master table written with type, severity, proximity, half-lives.
- [ ] Mann–Whitney (type) and Wilcoxon (outlet group) results computed + saved.
- [ ] One OLS regression fit and saved as LaTeX.
- [ ] Figures 1–4 saved as PNG + PDF.
- [ ] `outputs/RESULTS_SUMMARY.md` written, readable, with H1–H4 verdicts.
- [ ] API key read only from `MC_API_KEY` env var (never committed); everything
      reruns from `scripts/run_analysis.py` off the cache.

---

## 11. Coding conventions

- Pure functions in `src/`, thin orchestration in `scripts/`.
- Cache aggressively; the API is the slow + rate-limited part. Hit Media Cloud at
  most 3 times per crisis (overall/western/nonwestern) and never re-pull cached data.
- Every figure and table regenerates from one command — reproducibility is a
  stated contribution of the paper, so the code must actually deliver it.
- Keep a short docstring on each module describing its single responsibility.
