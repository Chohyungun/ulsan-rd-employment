"""Command-line interface for the study tables and local model fits."""

import argparse
from pathlib import Path

import pandas as pd

from .results import findings, load_results


def _fit(args: argparse.Namespace) -> dict[str, pd.DataFrame]:
    # Preserve leading zeroes in workplace and industry codes.
    data = pd.read_csv(args.input, dtype={"unit": str, "industry": str, "program": str})
    if args.model == "panel":
        from .panel import analyze_panel, compare_reports

        fitted = {"panel": analyze_panel(data, inference=args.inference)}
        if "rd_prior_alternate" in data:
            fitted["revisions"] = compare_reports(data)
        return fitted
    if args.model == "events":
        from .events import analyze_events

        annual, comparisons = analyze_events(data)
        return {"events": annual, "contrasts": comparisons}

    from .flows import analyze_flows, flow_totals, investment_counts, reported_rank_check

    return {
        "investment": investment_counts(data),
        "flows": analyze_flows(data),
        "totals": flow_totals(data),
        "rank": reported_rank_check(data),
    }


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog="ulsan-rd")
    commands = parser.add_subparsers(dest="action", required=True)
    for name, help_text in [
        ("verify", "Reconcile the published tables"),
        ("render", "Draw PNG and PDF figures"),
    ]:
        task = commands.add_parser(name, help=help_text)
        task.add_argument("--results", type=Path, default=Path("results"))
        if name == "render":
            task.add_argument("--out", type=Path, default=Path("outputs/figures"))
    fit = commands.add_parser("fit", help="Estimate models on a local, harmonized CSV")
    models = fit.add_subparsers(dest="model", required=True)
    for name in ["panel", "events", "flows"]:
        spec = models.add_parser(name)
        spec.add_argument("input", type=Path)
        spec.add_argument("--out", type=Path, default=Path("outputs") / name)
        if name == "panel":
            spec.add_argument("--inference", choices=["panel", "cluster_t"], default="panel")
    args = parser.parse_args(argv)
    try:
        if args.action == "fit":
            results = _fit(args)
            paths = {key: args.out / f"{key}.csv" for key in results}
            # Never overwrite an input or one of the study's reference tables.
            for path in paths.values():
                if path.exists():
                    raise FileExistsError(f"{path} already exists. Choose a new --out directory.")
            args.out.mkdir(exist_ok=True, parents=True)
            for key, table in results.items():
                table.to_csv(paths[key], index=False, mode="x")
            return
        tables = load_results(args.results)
        if args.action == "render":
            from .figures import render

            render(tables, args.out)
        print(findings(tables))
    except (ValueError, OSError, KeyError) as exc:
        parser.error(str(exc))
