"""Build workplace histories and link them to a local firm register."""

import argparse
import re
from collections import defaultdict
from difflib import SequenceMatcher
from pathlib import Path

import pandas as pd

_TAGS = re.compile(r"\(주\)|주식회사|㈜|\(유\)|유한회사|\(사\)|\(재\)|\(합\)|[\s·․.,\-()（）]+")
_FIELDS = ["ym", "bn6", "adpt", "name", "n", "acq", "loss", "in_ulsan"]
_RENAME = {"n": "members", "acq": "acquisitions", "loss": "losses"}


def _name(value: str) -> str:
    return _TAGS.sub("", value).lower()


def _require(data, fields):
    if missing := set(fields) - set(data):
        raise ValueError(f"Missing columns: {sorted(missing)}")


def workplaces(raw: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Separate concurrent names and consolidate duplicate workplace-month counts."""
    _require(raw, _FIELDS)
    d = raw[_FIELDS].copy()
    for field in ["bn6", "adpt", "ym", "name"]:
        d[field] = d[field].astype("string").fillna("").str.strip()
    if not d.ym.str.fullmatch(r"[0-9]{4}(0[1-9]|1[0-2])").all():
        raise ValueError("Expected YYYYMM")
    if not (d.bn6.str.fullmatch(r"[0-9]{6}") & d.adpt.str.fullmatch(r"[0-9]{8}")).all():
        raise ValueError("Check incomplete workplace keys before linkage")
    names = {name: _name(name) for name in d.name.unique()}
    d["name"] = d.name.map(names)
    if d.name.eq("").any():
        raise ValueError("Empty normalized workplace name")
    for field in [*_RENAME, "in_ulsan"]:
        values = pd.to_numeric(d[field], errors="raise")
        if values.isna().any() or values.lt(0).any() or values.mod(1).ne(0).any():
            raise ValueError(f"Invalid count in {field}")
        d[field] = values.astype("int64")
    if not d.in_ulsan.isin([0, 1]).all():
        raise ValueError("in_ulsan must be zero or one")
    base = d.bn6 + d.adpt
    concurrent = d.groupby([base, "ym"]).name.nunique().gt(1)
    multi = concurrent[concurrent].index.get_level_values(0)
    d["workplace"] = pd.factorize(base + d.name.where(base.isin(multi), ""), sort=True)[0]
    d["source_rows"] = 1
    aliases = d[["workplace", "bn6", "name"]].drop_duplicates().copy()
    aliases["in_ulsan"] = aliases.workplace.map(d.groupby("workplace").in_ulsan.max())
    monthly = (
        d.groupby(["workplace", "ym"], as_index=False)[[*_RENAME, "source_rows"]]
        .sum()
        .rename(columns=_RENAME)
    )
    ym = monthly.pop("ym")
    monthly["year"] = ym.str[:4].astype(int)
    monthly["month"] = ym.str[4:].astype(int)
    return aliases, monthly


def _similar(a: str, b: str) -> bool:
    if min(len(a), len(b)) >= 3 and (a in b or b in a):
        return True
    return SequenceMatcher(None, a, b).ratio() >= 0.8


def link_register(register: pd.DataFrame, aliases: pd.DataFrame) -> pd.DataFrame:
    """Resolve candidates across all aliases before accepting any approximate match."""
    _require(register, ["unit", "name", "biz"])
    _require(aliases, ["workplace", "bn6", "name", "in_ulsan"])
    if register.unit.isna().any() or register.unit.astype(str).str.strip().eq("").any():
        raise ValueError("Every firm requires a local key")
    by_prefix = defaultdict(list)
    by_name = defaultdict(set)
    for row in aliases.itertuples(index=False):
        by_prefix[row.bn6].append((row.workplace, row.name))
        if row.in_ulsan:
            by_name[row.name].add((row.workplace, row.bn6))
    rows = []
    for unit, group in register.groupby("unit"):
        names = {_name(str(x)) for x in group.name.dropna()} - {""}
        names = {n for n in names if len(n) >= 2}
        numbers = {re.sub(r"\D", "", str(b)) for b in group.biz.dropna()}
        prefixes = {b[:6] for b in numbers if len(b) == 10}
        candidates = [pair for p in prefixes for pair in by_prefix[p]]
        hits = {wid for wid, n in candidates if n in names}
        tier = "A"
        if not hits and prefixes:
            hits = {wid for wid, n in candidates if any(_similar(n, s) for s in names)}
            tier = "B" if len(hits) == 1 else "ambiguous"
        elif not prefixes:
            options = {pair for name in names for pair in by_name[name]}
            hits = {wid for wid, _ in options}
            tier = "C" if len({p for _, p in options}) == 1 else "ambiguous"
        if not hits:
            rows.append((unit, None, "unmatched"))
        elif tier == "ambiguous":
            rows.append((unit, None, tier))
        else:
            rows.extend((unit, wid, tier) for wid in sorted(hits))
    result = pd.DataFrame(rows, columns=["unit", "workplace", "tier"])
    result["workplace"] = result.workplace.astype("Int64")
    # Ambiguous ownership cannot be resolved by sorting on an arbitrary firm key.
    shared = result.workplace.notna() & result.workplace.duplicated(keep=False)
    result.loc[shared, "tier"] = "shared"
    return result


def linked_months(links: pd.DataFrame, monthly: pd.DataFrame) -> pd.DataFrame:
    """Restrict to one unshared workplace per firm with a matching registration prefix."""
    valid = links.tier.isin(["A", "B"]) & ~links.unit.duplicated(keep=False)
    return monthly.merge(links.loc[valid, ["workplace", "unit"]], on="workplace", validate="m:1")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("nps", type=Path)
    parser.add_argument("register", type=Path)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    raw = pd.read_csv(args.nps, usecols=_FIELDS, dtype=str, keep_default_na=False)
    registry = pd.read_csv(args.register, dtype=str, keep_default_na=False)
    aliases, months = workplaces(raw)
    links = link_register(registry, aliases)
    selected = linked_months(links, months)
    args.out.mkdir(parents=True, exist_ok=False)
    selected.to_csv(args.out / "monthly.csv", index=False)
    links.groupby("tier").unit.nunique().to_csv(args.out / "coverage.csv", header=["firms"])
    print(f"{selected.unit.nunique()} firms, {len(selected)} linked months")


if __name__ == "__main__":
    main()
