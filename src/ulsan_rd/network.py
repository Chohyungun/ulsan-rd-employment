"""Project dated program and document memberships into cumulative co-listing graphs."""

import argparse
from itertools import combinations
from pathlib import Path

import networkx as nx
import pandas as pd


def _memberships(data: pd.DataFrame) -> pd.DataFrame:
    fields = ["unit", "year", "group"]
    if missing := set(fields) - set(data):
        raise ValueError(f"Missing columns: {sorted(missing)}")
    df = data[fields].copy()
    for col in ["unit", "group"]:
        if df[col].isna().any() or df[col].astype(str).str.strip().eq("").any():
            raise ValueError("Members and group keys must be present")
        df[col] = df[col].astype(str)
    year = pd.to_numeric(df.year, errors="raise")
    if year.isna().any() or not (year.between(1000, 9999) & year.mod(1).eq(0)).all():
        raise ValueError("Expected a four-digit membership year")
    df["year"] = year.astype(int)
    if df.groupby("group").year.nunique().gt(1).any():
        raise ValueError("A group must identify one dated document or program-year")
    return df.drop_duplicates()


def projection(data: pd.DataFrame, through: int, *, max_size: int = 50) -> nx.Graph:
    """Each eligible group adds one unit of weighted degree to each member."""
    if max_size < 2:
        raise ValueError("Groups must have room for at least two members")
    df = _memberships(data)
    graph = nx.Graph()
    for _, part in df[df.year <= through].groupby("group"):
        if not 2 <= len(part) <= max_size:
            continue
        weight = 1 / (len(part) - 1)
        for u, v in combinations(sorted(part.unit), 2):
            if graph.has_edge(u, v):
                graph[u][v]["weight"] += weight
            else:
                graph.add_edge(u, v, weight=weight)
    return graph


def network_positions(graph: nx.Graph, units: list[str]) -> pd.DataFrame:
    """Use weighted Burt constraint and sampled unweighted shortest paths."""
    nodes = [u for u in dict.fromkeys(units) if u in graph]
    vertices = pd.Index(nodes, name="unit")
    if not nodes:
        return pd.DataFrame(index=vertices, columns=["degree", "constraint", "betweenness"])
    constraint = nx.constraint(graph, nodes=nodes, weight="weight")
    centrality = nx.betweenness_centrality(graph, k=min(300, len(graph)), seed=20261208)
    return pd.DataFrame(
        {
            "degree": [graph.degree(u) for u in nodes],
            "constraint": [constraint[u] for u in nodes],
            "betweenness": [centrality[u] for u in nodes],
        },
        index=vertices,
    )


def summaries(data: pd.DataFrame, start: int, stop: int) -> pd.DataFrame:
    """Publish counts only. Recompute the projection at each calendar cutoff."""
    if start > stop:
        raise ValueError("Years must be in ascending order")
    rows = []
    for year in range(start, stop + 1):
        graph = projection(data, year)
        rows.append((year, len(graph), graph.number_of_edges()))
    return pd.DataFrame(rows, columns=["through", "nodes", "edges"])


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("memberships", type=Path)
    parser.add_argument("--start", type=int, default=2018)
    parser.add_argument("--stop", type=int, default=2024)
    args = parser.parse_args()
    data = pd.read_csv(args.memberships, usecols=["unit", "year", "group"], dtype=str)
    print(summaries(data, args.start, args.stop).to_csv(index=False), end="")


if __name__ == "__main__":
    main()
