"""Compare pension enrollment at year-end with gross entries and program reports."""

import numpy as np
import pandas as pd
from scipy.stats import spearmanr

_GROUPS = ("expansion", "nonexpansion", "regional", "reported")
_COUNTS = ("opening", "closing", "acquisitions", "losses")


def _panel(
    data: pd.DataFrame, keys: list[str], counts: list[str], *, allow_repeats: bool = False
) -> pd.DataFrame:
    required = [*keys, *counts]
    missing = set(required).difference(data.columns)
    if missing:
        raise ValueError(f"Missing columns: {sorted(missing)}")
    d = data.copy()
    if d[keys].isna().any().any() or d["unit"].astype(str).str.strip().eq("").any():
        raise ValueError("Missing panel key")
    for col in ["year", *counts]:
        values = pd.to_numeric(d[col], errors="raise")
        if (values.isna() | values.lt(0) | values.mod(1).ne(0)).any():
            raise ValueError(f"{col} must contain nonnegative integers")
        d[col] = values.astype("int64")
    if not d["year"].between(1000, 9999).all():
        raise ValueError("Expected four-digit years")
    if not allow_repeats and d.duplicated(keys).any():
        raise ValueError(f"Duplicate observations for {keys}")
    return d


def annualize_flows(monthly: pd.DataFrame, *, complete_only: bool = True) -> pd.DataFrame:
    """Sum linked workplaces by month, then align entries and exits to stock changes.

    Pass one row per unit and month or supply a workplace column for multiple sites.
    In the extended panel, use November when December is absent and flag partial years.
    """
    keys = ["unit", "year", "month"]
    if "workplace" in monthly:
        keys.append("workplace")
    d = _panel(monthly, keys, ["month", "members", "acquisitions", "losses"])
    if not d["month"].between(1, 12).all():
        raise ValueError("Expected a month between 1 and 12")
    if "workplace" in d and d.duplicated(["workplace", "year", "month"]).any():
        raise ValueError("A workplace can belong to only one unit in a given month")

    by_year = ["unit", "year"]
    m = d.groupby([*by_year, "month"], as_index=False, observed=True)[
        ["members", "acquisitions", "losses"]
    ].sum()
    entries = m.groupby(by_year, observed=True).agg(
        acquisitions=("acquisitions", "sum"), months=("month", "size")
    )
    # The exit posted in December first affects January enrollment.
    exits = m.assign(year=m["year"] + m["month"].eq(12)).groupby(by_year, observed=True)
    losses = exits.agg(losses=("losses", "sum"), loss_months=("month", "size"))

    end = m[m["month"].ge(11)].drop_duplicates(by_year, keep="last")
    close = end.set_index(by_year)[["members", "month"]].rename(
        columns={"members": "closing", "month": "closing_month"}
    )
    start = close.reset_index()
    start["year"] += 1
    opening = start.set_index(by_year).rename(
        columns={"closing": "opening", "closing_month": "opening_month"}
    )
    out = entries.join([losses, opening, close]).reset_index()
    out["complete"] = (
        out["months"].eq(12)
        & out["loss_months"].eq(12)
        & out["opening_month"].eq(12)
        & out["closing_month"].eq(12)
    )
    out["change"] = out["closing"] - out["opening"]
    out["residual"] = out["change"] - (out["acquisitions"] - out["losses"])
    if complete_only:
        out = out[out["complete"]]
    return out.reset_index(drop=True)


def aggregate_reports(reports: pd.DataFrame) -> pd.DataFrame:
    """Keep the largest validated report per program, then sum across programs."""
    keys = ["unit", "year", "program"]
    missing = {*keys, "reported_hires"}.difference(reports.columns)
    if missing:
        raise ValueError(f"Missing columns: {sorted(missing)}")
    amounts = pd.to_numeric(reports["reported_hires"], errors="raise")
    d = _panel(
        reports.loc[amounts.between(0, 200)], keys[:2], ["reported_hires"], allow_repeats=True
    )
    panel = d.groupby(keys, dropna=False, observed=True, as_index=False)["reported_hires"].max()
    return panel.groupby(keys[:2], observed=True, as_index=False)["reported_hires"].sum()


def _prepare(data: pd.DataFrame) -> pd.DataFrame:
    d = _panel(data, ["unit", "year", "group"], list(_COUNTS)).reset_index(drop=True)
    if not d["group"].isin(_GROUPS).all():
        raise ValueError(f"Expected one of {_GROUPS}")
    mask = d["group"].eq("reported")
    if mask.any():
        if "reported_hires" not in d:
            raise ValueError("reported_hires is required for the reported group")
        hires = pd.to_numeric(d.loc[mask, "reported_hires"], errors="raise")
        if (hires.isna() | hires.lt(0) | hires.mod(1).ne(0)).any():
            raise ValueError("reported_hires must contain nonnegative integers")
        d["reported_hires"] = hires.reindex(d.index)
    else:
        d["reported_hires"] = np.nan
    d["change"] = d["closing"] - d["opening"]
    return d


def _summarize(d: pd.DataFrame, groups: tuple[str, ...]) -> pd.DataFrame:
    rows = []
    for group in groups:
        g = d[d["group"].eq(group)]
        delta = g["change"]
        falling = g[delta.lt(0)]
        rows.append(
            {
                "group": group,
                "n_obs": len(g),
                "n_units": g["unit"].nunique(),
                "increased": delta.gt(0).sum(),
                "unchanged": delta.eq(0).sum(),
                "decreased": len(falling),
                "no_growth_share": delta.le(0).mean() if len(g) else np.nan,
                "acquisitions": g["acquisitions"].sum(),
                "losses": g["losses"].sum(),
                "reported_hires": g["reported_hires"].sum() if group == "reported" else np.nan,
                "change": delta.sum(),
                "reported_in_decrease": (
                    falling["reported_hires"].sum() if group == "reported" else np.nan
                ),
                "change_in_decrease": falling["change"].sum(),
                "n_discrepant": delta.ne(g["acquisitions"] - g["losses"]).sum(),
            }
        )
    return pd.DataFrame(rows)


def investment_counts(data: pd.DataFrame) -> pd.DataFrame:
    """Compare all investment intervals before conditioning on pension entries."""
    frame = _prepare(data)
    frame = frame[frame.group.isin(_GROUPS[:2])].copy()
    if frame.duplicated(["unit", "year"]).any():
        raise ValueError("An investment interval cannot belong to both groups")
    frame["with_entry"] = frame.acquisitions.gt(0)
    frame["grew"] = frame.change.gt(0)
    frame["entry_and_growth"] = frame.with_entry & frame.grew
    return frame.groupby("group", as_index=False).agg(
        n_firms=("unit", "nunique"),
        n_obs=("unit", "size"),
        with_entry=("with_entry", "sum"),
        grew=("grew", "sum"),
        entry_and_growth=("entry_and_growth", "sum"),
    )


def growth_gap(data: pd.DataFrame, *, draws: int = 9999, seed: int = 20261213) -> pd.DataFrame:
    """Unadjusted growth probability gap with a paired firm-cluster bootstrap."""
    if draws < 1:
        raise ValueError("Expected positive bootstrap draws")
    counts = investment_counts(data).set_index("group")
    if set(counts.index) != set(_GROUPS[:2]):
        raise ValueError("Both investment groups are required")
    d = _prepare(data)
    d = d[d.group.isin(_GROUPS[:2])].copy()
    d["grew"] = d.change.gt(0).astype(int)
    cells = d.groupby(["unit", "group"]).grew.agg(["sum", "size"]).unstack(fill_value=0)
    # The same company may increase and decrease investment in different years.
    # Assign its entire history one multiplicity per draw.
    units = len(cells)
    rng = np.random.default_rng(seed)
    weights = rng.multinomial(units, np.full(units, 1 / units), size=draws)
    numerator = weights @ cells["sum"][list(_GROUPS[:2])].to_numpy()
    denom = weights @ cells["size"][list(_GROUPS[:2])].to_numpy()
    valid = (denom > 0).all(axis=1)
    if not valid.any():
        raise ValueError("No paired draws")
    rates = numerator[valid] / denom[valid]
    lo, hi = np.quantile(rates[:, 0] - rates[:, 1], [0.025, 0.975])
    full = counts.grew / counts.n_obs
    return pd.DataFrame(
        [
            dict(
                gap=full.expansion - full.nonexpansion,
                lower=lo,
                upper=hi,
                n_firms=units,
                valid_draws=int(valid.sum()),
            )
        ]
    )


def analyze_flows(data: pd.DataFrame) -> pd.DataFrame:
    """Figure 2. Condition on positive entries or, for reports, positive hires."""
    d = _prepare(data)
    positive = d["acquisitions"].where(d["group"].ne("reported"), d["reported_hires"]).gt(0)
    return _summarize(d[positive], _GROUPS)


def flow_totals(data: pd.DataFrame) -> pd.DataFrame:
    """Table 3. Include all regional recipients, even those with no entries."""
    d = _prepare(data)
    selected = (
        (d["group"].eq("expansion") & d["acquisitions"].gt(0) & d["change"].le(0))
        | d["group"].eq("regional")
        | (d["group"].eq("reported") & d["reported_hires"].gt(0))
    )
    return _summarize(d[selected], ("expansion", "regional", "reported"))


def reported_rank_check(data: pd.DataFrame) -> pd.DataFrame:
    """Compare positive hiring reports with net enrollment, keeping ties at the cutoff."""
    d = _prepare(data)
    g = d[d["group"].eq("reported") & d["reported_hires"].gt(0)]
    n = len(g)
    rho = p = np.nan
    if n >= 2 and g["reported_hires"].nunique() > 1 and g["change"].nunique() > 1:
        rho, p = spearmanr(g["reported_hires"], g["change"])
    k = min(n, max(1, round(n / 4)))
    hires = g.nlargest(k, "reported_hires", keep="all").index
    growth = g.nlargest(k, "change", keep="all").index
    return pd.DataFrame(
        [
            {
                "n_obs": n,
                "spearman": rho,
                "p_value": p,
                "top_n": k,
                "top_reported": len(hires),
                "top_change": len(growth),
                "top_overlap": len(hires.intersection(growth)),
            }
        ]
    )
