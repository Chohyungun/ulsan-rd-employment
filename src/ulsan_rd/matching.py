"""Regional support experiments using annual enrollment and a screened roster."""

import argparse
import sys
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import roc_auc_score
from sklearn.model_selection import GroupKFold
from sklearn.neighbors import NearestNeighbors

from .events import _select

_YEARS = range(2018, 2025)
_SPECS = {"full": 10, "growth": 10, "growth_k5": 5, "size": 10, "neighbors": 10}
_HISTORY = ("first_any", "first_other", "first_name")


def _prepare(panel: pd.DataFrame, roster: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame]:
    counts = _select(panel, ["unit", "year", "employment"], ["unit", "year"], ("employment",))
    extra = tuple(key for key in _HISTORY if key in roster)
    units = (
        _select(
            roster,
            ["unit", "cohort", "industry", "start_year", *extra],
            ["unit"],
            ("cohort", *extra),
        )
        .set_index("unit")
        .sort_index()
    )
    for key in ("cohort", *extra):
        values = pd.to_numeric(units[key], errors="raise").astype(float)
        if not (values.isna() | (values.between(1000, 9999) & values.mod(1).eq(0))).all():
            raise ValueError(f"Expected four-digit years for {key}")
        units[key] = values
    if units.cohort.lt(_YEARS.start).any():
        raise ValueError("Exclude earlier recipients from the roster")
    units["start_year"] = units.start_year.astype(int)
    values = pd.to_numeric(counts.employment, errors="raise").astype(float)
    if np.isinf(values).any() or values.lt(0).any():
        raise ValueError("Employment must be finite and nonnegative when observed")
    counts["log_size"] = np.log(values.where(values > 0))
    history = counts.loc[counts.year.between(2015, 2025) & counts.unit.isin(units.index)]
    logs = history.pivot(index="unit", columns="year", values="log_size").reindex(units.index)
    return units, logs


def _pairs(units: pd.DataFrame, logs: pd.DataFrame, mode: str) -> pd.DataFrame:
    """Keep reuse across recipients. Never select a control twice within a set."""
    rows = []
    k = _SPECS[mode]
    age_distance = mode in ("full", "neighbors")
    features = ["size", "growth", "age"] if age_distance else ["size", "growth"]
    if mode == "size":
        features = ["size"]
    for g in _YEARS:
        if not {g - 2, g - 1}.issubset(logs.columns):
            continue
        base = units.assign(
            size=logs[g - 1],
            growth=logs[g - 1] - logs[g - 2],
            age=g - 1 - units.start_year,
        ).dropna(subset=["growth"])
        base["band"] = np.searchsorted([2, 5, 10], base.age)
        treated = base.loc[base.cohort == g]
        pool = base.loc[base.cohort.isna() | (base.cohort > max(2024, g + 3))]
        scale = pool[features].std().replace(0, 1)
        for industry, group in treated.groupby("industry", observed=True):
            candidates = pool.loc[pool.industry == industry]
            if len(candidates) < 3:
                continue
            if mode == "neighbors":
                model = NearestNeighbors(n_neighbors=min(k, len(candidates)), metric="euclidean")
                model.fit((candidates[features] / scale).to_numpy())
                order = model.kneighbors(
                    (group[features] / scale).to_numpy(), return_distance=False
                )
                for recipient, indices in zip(group.index, order, strict=True):
                    rows.extend((recipient, c, g, False) for c in candidates.index[indices])
                continue
            for recipient, target in group.iterrows():
                local = (
                    candidates if age_distance else candidates.loc[candidates.band == target.band]
                )
                relaxed = not age_distance and len(local) < k
                if relaxed:
                    local = candidates
                difference = (local[features] - target[features].astype(float)) / scale
                nearest = difference.pow(2).sum(axis=1).nsmallest(k)
                rows.extend((recipient, c, g, relaxed) for c in nearest.index)
    if not rows:
        raise ValueError("No eligible matches with at least three same-industry controls")
    return pd.DataFrame(rows, columns=["recipient", "control", "cohort", "relaxed"])


def _outcomes(history: pd.Series, pairs: pd.DataFrame, side: str) -> pd.DataFrame:
    """Compute changes before averaging over observed members of each matched set."""
    years = pairs.cohort

    def at(offset: int) -> np.ndarray:
        key = pd.MultiIndex.from_arrays([pairs[side], years + offset])
        return history.reindex(key).to_numpy(dtype=float)

    baseline = at(-1)
    results = {"size": baseline, "growth": baseline - at(-2), "pre": at(-2) - at(-3)}
    for k in range(4):
        current = at(k)
        results[f"log_change_{k}"] = current - baseline
        results[f"change_{k}"] = np.exp(current) - np.exp(baseline)
        results[f"observed_{k}"] = np.where(
            (years + k).isin(history.index.levels[1]), np.isfinite(current), np.nan
        )
    return pd.DataFrame(results).groupby(pairs.recipient, sort=False).mean()


def analyze_matching(panel: pd.DataFrame, roster: pd.DataFrame) -> pd.DataFrame:
    """Compare size, prior growth, cumulative enrollment changes and observation rates."""
    units, logs = _prepare(panel, roster)
    history = logs.stack(future_stack=True)
    rows = []
    reference = None
    for mode in _SPECS:
        pairs = (
            _pairs(units, logs, mode).sort_values(["cohort", "recipient"]).reset_index(drop=True)
        )
        keys = pd.MultiIndex.from_frame(pairs[["recipient", "control", "cohort"]])
        if mode == "full":
            reference = keys
        overlap = len(keys.intersection(reference))
        treated = _outcomes(history, pairs, "recipient")
        controls = _outcomes(history, pairs, "control")
        differences = treated - controls
        for k in range(4):
            differences[f"adjusted_{k}"] = (
                differences[f"log_change_{k}"] - (k + 1) * differences.pre
            )
        rng = np.random.default_rng(20261208)
        draws = rng.integers(0, len(differences), size=(999, len(differences)))
        for measure, values in differences.items():
            # Resample recipient sets together, retaining the original missing data pattern.
            samples = values.to_numpy()[draws]
            n = np.isfinite(samples).sum(axis=1)
            estimates = np.nansum(samples, axis=1)[n > 0] / n[n > 0]
            rows.append(
                {
                    "mode": mode,
                    "measure": measure,
                    "n_matched": len(differences),
                    "n_pairs": len(pairs),
                    "n_shared_full": overlap,
                    "n_controls": pairs.control.nunique(),
                    "n_relaxed": pairs.loc[pairs.relaxed, "recipient"].nunique(),
                    "n_treated": values.count(),
                    "gap": values.mean(),
                    "std_error": estimates.std(ddof=1) if values.count() > 1 else np.nan,
                }
            )
    return pd.DataFrame(rows)


def analyze_selection(panel: pd.DataFrame, roster: pd.DataFrame) -> pd.DataFrame:
    """Predict first support using grouped out-of-fold probabilities."""
    units, logs = _prepare(panel, roster)
    industries = units.loc[units.cohort.isin(_YEARS), "industry"]
    rows = []
    for year in _YEARS:
        if year - 1 not in logs:
            continue
        eligible = units.industry.isin(industries) & (units.cohort.isna() | (units.cohort >= year))
        risk = units.loc[eligible & logs[year - 1].notna()].copy()
        risk["year"] = year
        risk["event"] = risk.cohort.eq(year).astype(int)
        risk["size"] = logs[year - 1]
        growth = risk["size"] - logs.get(year - 2, np.nan)
        risk["missing"] = growth.isna().astype(int)
        risk["growth"] = growth.clip(-1.5, 1.5).fillna(0)
        risk["age"] = np.searchsorted([2, 5, 10], year - risk.start_year)
        rows.append(risk)
    if not rows:
        raise ValueError("Missing pre-award observations")
    data = pd.concat(rows)
    groups = pd.factorize(data.index)[0]
    y = data.event.to_numpy()
    if data.index.nunique() < 5 or np.unique(y).size < 2:
        raise ValueError("Selection requires at least five units and both outcome classes")
    folds = list(GroupKFold(n_splits=5).split(data, y, groups))
    if any(np.unique(y[train]).size < 2 for train, _ in folds):
        raise ValueError("Each training fold must contain both outcome classes")
    fixed = pd.get_dummies(data[["industry", "year", "age"]].astype(str), drop_first=True)
    base = ["size", "growth", "missing"]
    models = {"size": ["size"], "growth": base}
    if "first_any" in data:
        data["prior"] = data.first_any.lt(data.year).astype(int)
        models["prior"] = [*base, "prior"]
        if "first_other" in data:
            data["other"] = data.first_other.lt(data.year).astype(int)
            models["both"] = [*base, "prior", "other"]
            models["records"] = ["prior", "other"]
            if "first_name" in data:
                data["expanded"] = (data.prior.eq(1) | data.first_name.lt(data.year)).astype(int)
                models["expanded"] = [*base, "expanded", "other"]
    results = []
    for name, columns in models.items():
        features = pd.concat([fixed, data[columns]], axis=1).to_numpy(dtype=float)
        prediction = np.empty(len(y))
        for train, test in folds:
            model = LogisticRegression(max_iter=2000).fit(features[train], y[train])
            prediction[test] = model.predict_proba(features[test])[:, 1]
        results.append(
            {
                "model": name,
                "n_units": data.index.nunique(),
                "n_obs": len(y),
                "events": int(y.sum()),
                "auc": roc_auc_score(y, prediction),
            }
        )
    return pd.DataFrame(results)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("analysis", choices=["match", "selection"])
    parser.add_argument("panel", type=Path)
    parser.add_argument("roster", type=Path)
    args = parser.parse_args()
    panel = pd.read_csv(args.panel, dtype={"unit": str})
    roster = pd.read_csv(args.roster, dtype={"unit": str, "industry": str})
    analyze = analyze_matching if args.analysis == "match" else analyze_selection
    analyze(panel, roster).to_csv(sys.stdout, index=False, lineterminator="\n")


if __name__ == "__main__":
    main()
