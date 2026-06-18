"""Master-table assembly, group comparisons, and OLS regression.

Single responsibility: turn cached coverage series into one master table (decay
half-lives per scope + EM-DAT severity + geographic proximity), run the
disaster-vs-conflict and Western-vs-non-Western tests and the OLS models, and
write every result to ``outputs/tables`` plus a human-readable
``outputs/RESULTS_SUMMARY.md`` (CLAUDE.md §6 ``analyze.py`` + §7).
"""

from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np
import pandas as pd
import pycountry
import statsmodels.formula.api as smf
from scipy import stats

from crisis_attention import geo
from crisis_attention.decay import DecayResult, analyze_decay
from crisis_attention.halflife_config import (
    EMDAT_XLSX,
    OUTPUTS_DIR,
    PROCESSED_DIR,
    SCOPES,
    TABLES_DIR,
    CollectionGroups,
    load_collections,
    load_crises,
)
from crisis_attention.mediacloud_fetch import load_cached

SCOPE_SUFFIX = {"overall": "", "western": "_w", "nonwestern": "_nw"}


# --- helpers ------------------------------------------------------------------

def iso2_to_iso3(iso2: str) -> str | None:
    try:
        return pycountry.countries.get(alpha_2=iso2.strip().upper()).alpha_3
    except (AttributeError, KeyError):
        return None


def best_half_life(result: DecayResult) -> float:
    """Prefer the fitted half-life; fall back to empirical when the fit is poor."""
    if result.fit_ok and np.isfinite(result.half_life_fit):
        return result.half_life_fit
    return result.half_life_emp


def _scope_decay(crisis_id: str, scope: str) -> DecayResult:
    frame = load_cached(crisis_id, scope)
    if frame is None:
        return analyze_decay(pd.DataFrame())
    return analyze_decay(frame, value_col="count")


# --- EM-DAT severity ----------------------------------------------------------

def emdat_severity(crises: pd.DataFrame, xlsx_path=EMDAT_XLSX) -> pd.DataFrame:
    """Look up headline EM-DAT deaths/affected per disaster crisis (ISO3 + year).

    Picks the maximum-deaths EM-DAT event in the crisis country and onset year
    (the dominant disaster). Conflicts and pre-2020 disasters return NaN and fall
    back to the seed ``deaths_approx`` downstream.
    """
    cols = ["id", "emdat_deaths", "emdat_affected", "emdat_disno"]
    if not xlsx_path.exists():
        return pd.DataFrame({c: pd.Series(dtype="object") for c in cols})

    emdat = pd.read_excel(xlsx_path)
    records = []
    for _, crisis in crises.iterrows():
        # EM-DAT only catalogues natural/technological disasters, never armed
        # conflicts. Matching a conflict on ISO3+year would pick up an unrelated
        # disaster's death toll, so skip conflicts entirely (severity falls back
        # to the seed table, which is 0 for conflicts -> NaN log_severity).
        if crisis["type"] != "disaster":
            records.append((crisis["id"], np.nan, np.nan, None))
            continue
        iso3 = iso2_to_iso3(crisis["country"])
        year = pd.to_datetime(crisis["onset_date"]).year
        match = emdat[(emdat["ISO"] == iso3) & (emdat["Start Year"] == year)]
        if match.empty or match["Total Deaths"].dropna().empty:
            records.append((crisis["id"], np.nan, np.nan, None))
            continue
        top = match.loc[match["Total Deaths"].idxmax()]
        records.append(
            (
                crisis["id"],
                float(top["Total Deaths"]),
                float(top["Total Affected"]) if pd.notna(top["Total Affected"]) else np.nan,
                top["DisNo."],
            )
        )
    return pd.DataFrame(records, columns=cols)


# --- master table -------------------------------------------------------------

def build_master(
    crises: pd.DataFrame | None = None,
    groups: CollectionGroups | None = None,
) -> pd.DataFrame:
    """One row per crisis: per-scope half-lives + severity + proximity."""
    crises = load_crises() if crises is None else crises
    groups = load_collections() if groups is None else groups

    rows = []
    for _, crisis in crises.iterrows():
        record: dict = {
            "id": crisis["id"],
            "name": crisis["name"],
            "type": crisis["type"],
            "country": crisis["country"],
            "iso3": iso2_to_iso3(crisis["country"]),
            "onset_date": pd.to_datetime(crisis["onset_date"]).date().isoformat(),
            "deaths_approx_seed": crisis["deaths_approx"],
        }
        for scope in SCOPES:
            res = _scope_decay(crisis["id"], scope)
            sfx = SCOPE_SUFFIX[scope]
            record[f"half_life_fit{sfx}"] = res.half_life_fit
            record[f"half_life_emp{sfx}"] = res.half_life_emp
            record[f"r2{sfx}"] = res.r2
            record[f"fit_ok{sfx}"] = res.fit_ok
            record[f"half_life_best{sfx}"] = best_half_life(res)
            if scope == "overall":
                record["peak_date"] = (
                    res.peak_date.date().isoformat() if res.peak_date is not None else None
                )
                record["peak_value"] = res.peak_value
                record["n_local_peaks"] = res.n_local_peaks
                record["n_points"] = res.n_points
        # proximity
        try:
            record["proximity_km"] = geo.proximity(crisis["country"])
            record["log_proximity"] = math.log10(record["proximity_km"])
        except KeyError:
            record["proximity_km"] = np.nan
            record["log_proximity"] = np.nan
        rows.append(record)

    master = pd.DataFrame(rows)

    # severity: EM-DAT headline deaths, else seed deaths_approx (disasters only)
    severity = emdat_severity(crises)
    master = master.merge(severity, on="id", how="left")
    master["deaths_used"] = master["emdat_deaths"]
    seed_fallback = master["deaths_used"].isna() & (master["deaths_approx_seed"] > 0)
    master.loc[seed_fallback, "deaths_used"] = master.loc[seed_fallback, "deaths_approx_seed"]
    master["severity_source"] = np.where(
        master["emdat_deaths"].notna(), "emdat",
        np.where(master["deaths_approx_seed"] > 0, "seed_approx", "none"),
    )
    master["log_severity"] = master["deaths_used"].apply(
        lambda d: math.log10(d) if pd.notna(d) and d > 0 else np.nan
    )
    return master


def to_long(master: pd.DataFrame) -> pd.DataFrame:
    """Crisis x outlet-group long form for the paired test and group OLS."""
    frames = []
    for group, sfx in (("western", "_w"), ("nonwestern", "_nw")):
        sub = master[[
            "id", "name", "type", "log_severity", "log_proximity",
            f"half_life_best{sfx}", f"r2{sfx}", f"fit_ok{sfx}",
        ]].copy()
        sub = sub.rename(columns={
            f"half_life_best{sfx}": "half_life_best",
            f"r2{sfx}": "r2",
            f"fit_ok{sfx}": "fit_ok",
        })
        sub["group"] = group
        frames.append(sub)
    return pd.concat(frames, ignore_index=True)


# --- statistical tests --------------------------------------------------------

@dataclass
class TestResult:
    name: str
    statistic: float
    pvalue: float
    effect_size: float
    effect_label: str
    n: int
    detail: str


def mannwhitney_type(master: pd.DataFrame) -> TestResult:
    """Disaster vs conflict half-life (independent samples)."""
    valid = master.dropna(subset=["half_life_best"])
    disaster = valid.loc[valid["type"] == "disaster", "half_life_best"]
    conflict = valid.loc[valid["type"] == "conflict", "half_life_best"]
    u, p = stats.mannwhitneyu(disaster, conflict, alternative="two-sided")
    n1, n2 = len(disaster), len(conflict)
    rbc = 1.0 - (2.0 * u) / (n1 * n2)  # rank-biserial correlation
    detail = (
        f"disaster median={disaster.median():.1f}d (n={n1}), "
        f"conflict median={conflict.median():.1f}d (n={n2})"
    )
    return TestResult("Mann-Whitney U (type)", float(u), float(p), float(rbc),
                      "rank-biserial r", n1 + n2, detail)


def wilcoxon_group(master: pd.DataFrame) -> TestResult:
    """Western vs non-Western half-life, paired across crises."""
    paired = master.dropna(subset=["half_life_best_w", "half_life_best_nw"])
    west = paired["half_life_best_w"]
    nonwest = paired["half_life_best_nw"]
    stat, p = stats.wilcoxon(west, nonwest)
    diff = west - nonwest
    n = len(paired)
    # matched-pairs rank-biserial effect size
    n_pos = int((diff > 0).sum())
    n_neg = int((diff < 0).sum())
    rbc = (n_pos - n_neg) / n if n else float("nan")
    detail = (
        f"western median={west.median():.1f}d, non-western median={nonwest.median():.1f}d, "
        f"median paired diff (W-NW)={diff.median():.1f}d"
    )
    return TestResult("Wilcoxon signed-rank (outlet group)", float(stat), float(p),
                      float(rbc), "matched-pairs rank-biserial", n, detail)


# --- regression ---------------------------------------------------------------

def ols_models(master: pd.DataFrame, long: pd.DataFrame) -> dict[str, object]:
    """Fit the OLS models. Severity is estimable only on the disaster subsample
    (EM-DAT has no conflict death tolls), so we report it separately."""
    models: dict[str, object] = {}

    full = master.dropna(subset=["half_life_best", "log_proximity"])
    models["full_type_proximity"] = smf.ols(
        "half_life_best ~ C(type) + log_proximity", data=full
    ).fit()

    disasters = master[(master["type"] == "disaster")].dropna(
        subset=["half_life_best", "log_severity", "log_proximity"]
    )
    if len(disasters) >= 4:
        models["disaster_severity_proximity"] = smf.ols(
            "half_life_best ~ log_severity + log_proximity", data=disasters
        ).fit()

    long_valid = long.dropna(subset=["half_life_best", "log_proximity"])
    models["long_group"] = smf.ols(
        "half_life_best ~ C(type) + C(group) + log_proximity", data=long_valid
    ).fit()
    return models


# --- orchestration ------------------------------------------------------------

def write_tables(master: pd.DataFrame, tests: list[TestResult], models: dict) -> None:
    TABLES_DIR.mkdir(parents=True, exist_ok=True)
    PROCESSED_DIR.mkdir(parents=True, exist_ok=True)

    master.to_csv(PROCESSED_DIR / "master_table.csv", index=False)
    master.to_csv(TABLES_DIR / "master_table.csv", index=False)

    hl_cols = [
        "id", "name", "type", "onset_date", "peak_date", "peak_value",
        "half_life_fit", "r2", "fit_ok", "half_life_emp", "half_life_best",
        "half_life_best_w", "half_life_best_nw",
        "deaths_used", "severity_source", "log_severity",
        "proximity_km", "log_proximity", "n_local_peaks",
    ]
    hl = master[hl_cols].copy()
    hl.to_csv(TABLES_DIR / "half_life_table.csv", index=False)
    _write_latex(hl.round(2), TABLES_DIR / "half_life_table.tex",
                 caption="Per-crisis coverage peak and attention half-lives (days).",
                 label="tab:halflife")

    tests_df = pd.DataFrame([t.__dict__ for t in tests])
    tests_df.to_csv(TABLES_DIR / "group_tests.csv", index=False)
    _write_latex(tests_df.round(4), TABLES_DIR / "group_tests.tex",
                 caption="Group comparison tests for attention half-life.",
                 label="tab:tests")

    for name, model in models.items():
        with open(TABLES_DIR / f"ols_{name}.tex", "w", encoding="utf-8") as fh:
            fh.write(model.summary().as_latex())
        with open(TABLES_DIR / f"ols_{name}.txt", "w", encoding="utf-8") as fh:
            fh.write(str(model.summary()))


def _write_latex(frame: pd.DataFrame, path, caption: str, label: str) -> None:
    latex = frame.to_latex(index=False, longtable=False, caption=caption, label=label)
    path.write_text(latex, encoding="utf-8")


def write_summary(master: pd.DataFrame, tests: list[TestResult], models: dict) -> str:
    """Write the human-readable RESULTS_SUMMARY.md with H1-H4 verdicts."""
    mw = next(t for t in tests if t.name.startswith("Mann-Whitney"))
    wx = next(t for t in tests if t.name.startswith("Wilcoxon"))

    valid = master.dropna(subset=["half_life_best"])
    dis_med = valid.loc[valid["type"] == "disaster", "half_life_best"].median()
    con_med = valid.loc[valid["type"] == "conflict", "half_life_best"].median()

    paired = master.dropna(subset=["half_life_best_w", "half_life_best_nw"])
    west_med = paired["half_life_best_w"].median()
    nonwest_med = paired["half_life_best_nw"].median()

    full = models["full_type_proximity"]
    prox_coef = full.params.get("log_proximity", float("nan"))
    prox_p = full.pvalues.get("log_proximity", float("nan"))

    sev_line = "Severity model not estimated (insufficient disaster severity data)."
    if "disaster_severity_proximity" in models:
        sev = models["disaster_severity_proximity"]
        sev_line = (
            f"Disaster-only OLS: log_severity coef={sev.params.get('log_severity', float('nan')):.2f} "
            f"(p={sev.pvalues.get('log_severity', float('nan')):.3f}), "
            f"log_proximity coef={sev.params.get('log_proximity', float('nan')):.2f} "
            f"(p={sev.pvalues.get('log_proximity', float('nan')):.3f})."
        )

    h1 = "SUPPORTED" if dis_med < con_med else "NOT SUPPORTED"
    h4_supported = (
        "disaster_severity_proximity" in models
        and models["disaster_severity_proximity"].pvalues.get("log_proximity", 1)
        < models["disaster_severity_proximity"].pvalues.get("log_severity", 1)
    )

    n_excluded = int((~master["fit_ok"]).sum())
    excluded_ids = master.loc[~master["fit_ok"], "id"].tolist()

    lines = [
        "# Results Summary — The Half-Life of a Crisis",
        "",
        "Generated by `crisis-attention halflife-analyze`. All figures regenerate "
        "from the cached Media Cloud pulls; nothing here is hand-edited.",
        "",
        f"- Crises analysed: {len(master)} "
        f"({(master['type'] == 'disaster').sum()} disasters, "
        f"{(master['type'] == 'conflict').sum()} conflicts)",
        f"- Crises with a poor overall fit (R^2 < 0.5, empirical half-life "
        f"preferred): {n_excluded} {excluded_ids if excluded_ids else ''}",
        "",
        "## Half-life table (overall scope)",
        "",
        master[["name", "type", "peak_date", "half_life_best", "r2", "fit_ok"]]
        .round(2)
        .to_markdown(index=False),
        "",
        "## Statistical tests",
        "",
        f"- **{mw.name}:** U={mw.statistic:.1f}, p={mw.pvalue:.3f}, "
        f"{mw.effect_label}={mw.effect_size:.2f}. {mw.detail}.",
        f"- **{wx.name}:** W={wx.statistic:.1f}, p={wx.pvalue:.3f}, "
        f"{wx.effect_label}={wx.effect_size:.2f}. {wx.detail}.",
        "",
        "## Regression",
        "",
        f"- Full-sample OLS (type + proximity): log_proximity coef={prox_coef:.2f} "
        f"(p={prox_p:.3f}). Severity is omitted here because EM-DAT carries no "
        "comparable conflict death tolls.",
        f"- {sev_line}",
        "",
        "## Hypothesis verdicts",
        "",
        f"- **H1** (disasters decay faster than conflicts): {h1} — "
        f"disaster median {dis_med:.1f}d vs conflict median {con_med:.1f}d "
        f"(Mann-Whitney p={mw.pvalue:.3f}).",
        f"- **H2** (Western outlets linger on proximate crises): "
        f"western median {west_med:.1f}d vs non-western {nonwest_med:.1f}d "
        f"(Wilcoxon p={wx.pvalue:.3f}); inspect the per-crisis slope chart (Fig 3) "
        "for the proximity pattern (Ukraine/Turkey vs Sudan/Libya).",
        f"- **H3** (severity is a weak, noisy predictor): {sev_line}",
        f"- **H4** (proximity predicts better than severity): "
        f"{'SUPPORTED' if h4_supported else 'INCONCLUSIVE'} on the disaster subsample.",
        "",
        "## Caveats",
        "",
        "- Small N (15 crises) — all tests are underpowered; treat p-values as "
        "directional, not confirmatory.",
        "- Conflicts lack EM-DAT death tolls, so severity is analysed on the "
        "disaster subsample only. This is a known limitation to flag in the paper.",
        "- Pre-2020 disasters (Sulawesi 2018, Cyclone Idai 2019) use the seed "
        "`deaths_approx` for severity because the provided EM-DAT export starts in 2020.",
    ]
    summary = "\n".join(lines)
    (OUTPUTS_DIR / "RESULTS_SUMMARY.md").write_text(summary, encoding="utf-8")
    return summary


def run_analysis() -> dict:
    """End-to-end stats path: master table -> tests -> OLS -> tables + summary."""
    crises = load_crises()
    groups = load_collections()
    master = build_master(crises, groups)
    long = to_long(master)
    tests = [mannwhitney_type(master), wilcoxon_group(master)]
    models = ols_models(master, long)
    write_tables(master, tests, models)
    summary = write_summary(master, tests, models)
    return {"master": master, "long": long, "tests": tests, "models": models, "summary": summary}
