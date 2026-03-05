#!/usr/bin/env python3
"""Export ERCOT LMP data to CSV/Excel with filtering.

Usage:
    # Export all RTM data for 2024
    python -m scripts.export --type RTM --year 2024 -o outputs/rtm_2024.csv

    # Export specific node
    python -m scripts.export --node HB_HOUSTON --date-from 2024-01-01 --date-to 2024-12-31

    # Export hubs only, aggregated to daily
    python -m scripts.export --node-type hub --aggregate daily -o outputs/hubs_daily.csv

    # Export from SQLite with custom SQL
    python -m scripts.export --sql "SELECT * FROM lmp_data WHERE lmp > 1000"
"""

import argparse
import logging
import sys
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).parent.parent))

from src.config import OUTPUTS_DIR, PROCESSED_DIR
from src.database import ERCOTDatabase
from src.parser import load_parquet

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
)
logger = logging.getLogger(__name__)


def filter_dataframe(df: pd.DataFrame, args) -> pd.DataFrame:
    """Apply filters to DataFrame."""
    if args.type:
        df = df[df["settlement_type"] == args.type.upper()]

    if args.node:
        df = df[df["settlement_point"] == args.node]

    if args.node_type:
        df = df[df["node_type"] == args.node_type]

    if args.date_from:
        df = df[df["timestamp"] >= pd.Timestamp(args.date_from)]

    if args.date_to:
        df = df[df["timestamp"] <= pd.Timestamp(args.date_to)]

    if args.min_price is not None:
        df = df[df["lmp"] >= args.min_price]

    if args.max_price is not None:
        df = df[df["lmp"] <= args.max_price]

    return df


def aggregate_dataframe(df: pd.DataFrame, freq: str) -> pd.DataFrame:
    """Aggregate to hourly or daily."""
    if "timestamp" not in df.columns:
        return df

    df = df.copy()
    df["timestamp"] = pd.to_datetime(df["timestamp"])

    freq_map = {"hourly": "h", "daily": "D", "weekly": "W", "monthly": "MS"}
    pd_freq = freq_map.get(freq, freq)

    numeric_cols = ["lmp", "energy_component", "congestion_component", "loss_component"]
    available_numeric = [c for c in numeric_cols if c in df.columns]

    group_cols = ["settlement_point", "settlement_type", "node_type"]
    available_groups = [c for c in group_cols if c in df.columns]

    df.set_index("timestamp", inplace=True)
    grouped = df.groupby(available_groups)
    result = grouped[available_numeric].resample(pd_freq).mean()
    result = result.reset_index()

    return result


def main():
    parser = argparse.ArgumentParser(description="Export ERCOT LMP data")
    parser.add_argument("-o", "--output", type=str,
                        help="Output file path (default: outputs/export.csv)")
    parser.add_argument("--format", choices=["csv", "excel", "parquet"],
                        default="csv", help="Output format")

    # Filters
    parser.add_argument("--type", choices=["DAM", "RTM"],
                        help="Settlement type filter")
    parser.add_argument("--node", type=str,
                        help="Settlement point name (e.g., HB_HOUSTON)")
    parser.add_argument("--node-type", choices=["hub", "load_zone", "resource_node"],
                        help="Node type filter")
    parser.add_argument("--date-from", type=str, help="Start date (YYYY-MM-DD)")
    parser.add_argument("--date-to", type=str, help="End date (YYYY-MM-DD)")
    parser.add_argument("--year", type=int, help="Filter to specific year")
    parser.add_argument("--min-price", type=float, help="Minimum LMP filter")
    parser.add_argument("--max-price", type=float, help="Maximum LMP filter")

    # Aggregation
    parser.add_argument("--aggregate", choices=["hourly", "daily", "weekly", "monthly"],
                        help="Aggregate time resolution")

    # Source
    parser.add_argument("--from-db", action="store_true",
                        help="Read from SQLite instead of Parquet")
    parser.add_argument("--sql", type=str,
                        help="Custom SQL query (with --from-db)")

    args = parser.parse_args()

    # Set default date range from --year
    if args.year:
        if not args.date_from:
            args.date_from = f"{args.year}-01-01"
        if not args.date_to:
            args.date_to = f"{args.year}-12-31"

    # Load data
    if args.from_db or args.sql:
        db = ERCOTDatabase()
        if args.sql:
            df = db.query(args.sql)
        else:
            conditions = []
            params = []
            if args.date_from:
                conditions.append("timestamp >= ?")
                params.append(args.date_from)
            if args.date_to:
                conditions.append("timestamp <= ?")
                params.append(args.date_to + " 23:59:59")
            if args.type:
                conditions.append("settlement_type = ?")
                params.append(args.type.upper())
            if args.node:
                conditions.append("settlement_point = ?")
                params.append(args.node)
            if args.node_type:
                conditions.append("node_type = ?")
                params.append(args.node_type)

            where = " AND ".join(conditions) if conditions else "1=1"
            df = db.query(f"SELECT * FROM lmp_data WHERE {where}", tuple(params))
    else:
        # Build parquet filters
        filters = []
        if args.year:
            filters.append(("year", "=", args.year))
        if args.type:
            filters.append(("settlement_type", "=", args.type.upper()))

        df = load_parquet(PROCESSED_DIR, filters=filters or None)

        if df.empty:
            logger.warning("No data found matching filters")
            return

        df = filter_dataframe(df, args)

    logger.info(f"Loaded {len(df):,} rows")

    if df.empty:
        logger.warning("No data after filtering")
        return

    # Aggregate if requested
    if args.aggregate:
        df = aggregate_dataframe(df, args.aggregate)
        logger.info(f"Aggregated to {len(df):,} rows ({args.aggregate})")

    # Remove partition columns from output
    for col in ["year", "month"]:
        if col in df.columns:
            df.drop(columns=[col], inplace=True)

    # Output
    output_path = args.output
    if not output_path:
        output_path = str(OUTPUTS_DIR / f"export.{args.format}")
        if args.format == "excel":
            output_path = str(OUTPUTS_DIR / "export.xlsx")

    output_path = Path(output_path)
    output_path.parent.mkdir(parents=True, exist_ok=True)

    if args.format == "csv":
        df.to_csv(output_path, index=False)
    elif args.format == "excel":
        # Excel has a row limit, warn if too large
        if len(df) > 1_048_576:
            logger.warning(f"Data has {len(df):,} rows, exceeding Excel limit. "
                           "Truncating to 1M rows.")
            df = df.head(1_048_576)
        df.to_excel(output_path, index=False)
    elif args.format == "parquet":
        df.to_parquet(output_path, index=False)

    size_mb = output_path.stat().st_size / (1024 * 1024)
    logger.info(f"Exported {len(df):,} rows to {output_path} ({size_mb:.1f} MB)")


if __name__ == "__main__":
    main()
