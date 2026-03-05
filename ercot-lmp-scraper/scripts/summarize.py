#!/usr/bin/env python3
"""Print summary statistics of downloaded ERCOT LMP data.

Usage:
    python -m scripts.summarize                  # Summarize from Parquet
    python -m scripts.summarize --from-db        # Summarize from SQLite
    python -m scripts.summarize --year 2024      # Specific year
"""

import argparse
import logging
import sys
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).parent.parent))

from src.config import PROCESSED_DIR
from src.database import ERCOTDatabase
from src.parser import load_parquet

logging.basicConfig(level=logging.INFO, format="%(message)s")
logger = logging.getLogger(__name__)


def summarize(df: pd.DataFrame):
    """Print comprehensive summary statistics."""
    if df.empty:
        print("No data available.")
        return

    df = df.copy()
    df["timestamp"] = pd.to_datetime(df["timestamp"])

    print("=" * 70)
    print("ERCOT LMP DATA SUMMARY")
    print("=" * 70)

    # Basic stats
    print(f"\nTotal rows:           {len(df):,}")
    print(f"Date range:           {df['timestamp'].min()} to {df['timestamp'].max()}")
    print(f"Unique nodes:         {df['settlement_point'].nunique():,}")

    if "settlement_type" in df.columns:
        print(f"\nBy settlement type:")
        for st, count in df["settlement_type"].value_counts().items():
            print(f"  {st}: {count:,} rows")

    if "node_type" in df.columns:
        print(f"\nBy node type:")
        for nt, count in df["node_type"].value_counts().items():
            print(f"  {nt}: {count:,} rows")

    # Average LMP by year
    print(f"\n{'─' * 70}")
    print("AVERAGE LMP BY YEAR ($/MWh)")
    print(f"{'─' * 70}")
    df["year"] = df["timestamp"].dt.year
    yearly = df.groupby("year")["lmp"].agg(["mean", "median", "min", "max", "count"])
    for year, row in yearly.iterrows():
        print(f"  {year}: mean=${row['mean']:.2f}  median=${row['median']:.2f}  "
              f"min=${row['min']:.2f}  max=${row['max']:.2f}  "
              f"({row['count']:,.0f} records)")

    # Top 10 most expensive nodes
    print(f"\n{'─' * 70}")
    print("TOP 10 MOST EXPENSIVE NODES (by average LMP)")
    print(f"{'─' * 70}")
    node_avg = df.groupby("settlement_point")["lmp"].mean().sort_values(ascending=False)
    for i, (node, avg) in enumerate(node_avg.head(10).items()):
        print(f"  {i+1:2d}. {node:<40s} ${avg:.2f}/MWh")

    # Top 10 cheapest nodes
    print(f"\n{'─' * 70}")
    print("TOP 10 CHEAPEST NODES (by average LMP)")
    print(f"{'─' * 70}")
    for i, (node, avg) in enumerate(node_avg.tail(10).items()):
        print(f"  {i+1:2d}. {node:<40s} ${avg:.2f}/MWh")

    # Negative pricing
    print(f"\n{'─' * 70}")
    print("NEGATIVE PRICING BY YEAR")
    print(f"{'─' * 70}")
    for year in sorted(df["year"].unique()):
        year_data = df[df["year"] == year]
        neg_count = (year_data["lmp"] < 0).sum()
        neg_pct = neg_count / len(year_data) * 100
        print(f"  {year}: {neg_count:,} intervals ({neg_pct:.2f}%)")

    # Price spikes
    print(f"\n{'─' * 70}")
    print("PRICE SPIKE FREQUENCY")
    print(f"{'─' * 70}")
    thresholds = [100, 500, 1000, 5000]
    for t in thresholds:
        count = (df["lmp"] > t).sum()
        pct = count / len(df) * 100
        print(f"  > ${t:,}/MWh: {count:,} intervals ({pct:.4f}%)")

    # Overall stats
    print(f"\n{'─' * 70}")
    print("OVERALL PRICE STATISTICS")
    print(f"{'─' * 70}")
    print(f"  Mean:    ${df['lmp'].mean():.2f}/MWh")
    print(f"  Median:  ${df['lmp'].median():.2f}/MWh")
    print(f"  Std Dev: ${df['lmp'].std():.2f}/MWh")
    print(f"  Min:     ${df['lmp'].min():.2f}/MWh")
    print(f"  Max:     ${df['lmp'].max():.2f}/MWh")
    print(f"  P5:      ${df['lmp'].quantile(0.05):.2f}/MWh")
    print(f"  P95:     ${df['lmp'].quantile(0.95):.2f}/MWh")
    print(f"  P99:     ${df['lmp'].quantile(0.99):.2f}/MWh")

    print("\n" + "=" * 70)


def main():
    parser = argparse.ArgumentParser(description="Summarize ERCOT LMP data")
    parser.add_argument("--from-db", action="store_true",
                        help="Read from SQLite instead of Parquet")
    parser.add_argument("--year", type=int, help="Filter to specific year")
    parser.add_argument("--type", choices=["DAM", "RTM"],
                        help="Filter by settlement type")

    args = parser.parse_args()

    if args.from_db:
        db = ERCOTDatabase()
        conditions = []
        params = []
        if args.year:
            conditions.append("timestamp LIKE ?")
            params.append(f"{args.year}%")
        if args.type:
            conditions.append("settlement_type = ?")
            params.append(args.type)

        where = " AND ".join(conditions) if conditions else "1=1"
        df = db.query(f"SELECT * FROM lmp_data WHERE {where}", tuple(params))
    else:
        filters = []
        if args.year:
            filters.append(("year", "=", args.year))
        if args.type:
            filters.append(("settlement_type", "=", args.type))
        df = load_parquet(PROCESSED_DIR, filters=filters or None)

    summarize(df)


if __name__ == "__main__":
    main()
