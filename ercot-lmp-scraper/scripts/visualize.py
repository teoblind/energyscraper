#!/usr/bin/env python3
"""Generate visualizations of ERCOT LMP data.

Outputs saved to outputs/ directory. Does NOT display charts.

Usage:
    python -m scripts.visualize                  # All charts from Parquet
    python -m scripts.visualize --from-db        # From SQLite
    python -m scripts.visualize --chart avg_lmp  # Specific chart only
"""

import argparse
import logging
import sys
from pathlib import Path

import matplotlib
matplotlib.use("Agg")  # Non-interactive backend
import matplotlib.pyplot as plt
import matplotlib.ticker as ticker
import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).parent.parent))

from src.config import OUTPUTS_DIR, PROCESSED_DIR
from src.database import ERCOTDatabase
from src.parser import load_parquet

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
logger = logging.getLogger(__name__)

OUTPUTS_DIR.mkdir(parents=True, exist_ok=True)


def chart_avg_lmp_by_year(df: pd.DataFrame):
    """Annual average LMP trend."""
    df = df.copy()
    df["year"] = pd.to_datetime(df["timestamp"]).dt.year

    yearly = df.groupby("year")["lmp"].mean()

    fig, ax = plt.subplots(figsize=(12, 6))
    yearly.plot(kind="bar", ax=ax, color="#2196F3", edgecolor="white")
    ax.set_title("ERCOT Average LMP by Year", fontsize=16, fontweight="bold")
    ax.set_xlabel("Year")
    ax.set_ylabel("Average LMP ($/MWh)")
    ax.yaxis.set_major_formatter(ticker.FormatStrFormatter("$%.0f"))
    plt.xticks(rotation=45)
    plt.tight_layout()

    path = OUTPUTS_DIR / "avg_lmp_by_year.png"
    fig.savefig(path, dpi=150)
    plt.close(fig)
    logger.info(f"Saved: {path}")


def chart_negative_price_frequency(df: pd.DataFrame):
    """Negative pricing hours by year."""
    df = df.copy()
    df["year"] = pd.to_datetime(df["timestamp"]).dt.year

    neg_by_year = df.groupby("year").apply(
        lambda x: (x["lmp"] < 0).sum() / len(x) * 100
    )

    fig, ax = plt.subplots(figsize=(12, 6))
    neg_by_year.plot(kind="bar", ax=ax, color="#F44336", edgecolor="white")
    ax.set_title("ERCOT Negative Pricing Frequency by Year", fontsize=16,
                 fontweight="bold")
    ax.set_xlabel("Year")
    ax.set_ylabel("% of Intervals with Negative LMP")
    ax.yaxis.set_major_formatter(ticker.FormatStrFormatter("%.1f%%"))
    plt.xticks(rotation=45)
    plt.tight_layout()

    path = OUTPUTS_DIR / "negative_price_frequency.png"
    fig.savefig(path, dpi=150)
    plt.close(fig)
    logger.info(f"Saved: {path}")


def chart_price_duration_curve(df: pd.DataFrame):
    """Price duration curve (all prices sorted descending)."""
    prices = df["lmp"].dropna().sort_values(ascending=False).reset_index(drop=True)
    pct = np.arange(len(prices)) / len(prices) * 100

    fig, ax = plt.subplots(figsize=(12, 6))
    ax.plot(pct, prices.values, color="#4CAF50", linewidth=0.5)
    ax.set_title("ERCOT Price Duration Curve", fontsize=16, fontweight="bold")
    ax.set_xlabel("% of Time")
    ax.set_ylabel("LMP ($/MWh)")
    ax.set_xlim(0, 100)
    ax.yaxis.set_major_formatter(ticker.FormatStrFormatter("$%.0f"))

    # Clip extreme outliers for readability
    p99 = prices.quantile(0.01)  # Top 1% threshold
    p01 = prices.quantile(0.99)  # Bottom 1% threshold
    ax.set_ylim(min(p01, -50), min(p99 * 1.2, 500))
    ax.axhline(y=0, color="red", linestyle="--", alpha=0.5)

    plt.tight_layout()

    path = OUTPUTS_DIR / "price_duration_curve.png"
    fig.savefig(path, dpi=150)
    plt.close(fig)
    logger.info(f"Saved: {path}")


def chart_heatmap_by_hour(df: pd.DataFrame):
    """Average LMP by hour-of-day x month heatmap."""
    df = df.copy()
    ts = pd.to_datetime(df["timestamp"])
    df["hour"] = ts.dt.hour
    df["month"] = ts.dt.month

    pivot = df.pivot_table(values="lmp", index="hour", columns="month",
                            aggfunc="mean")

    fig, ax = plt.subplots(figsize=(14, 8))
    im = ax.imshow(pivot.values, aspect="auto", cmap="YlOrRd",
                    interpolation="nearest")
    ax.set_title("ERCOT Average LMP by Hour × Month", fontsize=16,
                 fontweight="bold")
    ax.set_xlabel("Month")
    ax.set_ylabel("Hour of Day")

    month_labels = ["Jan", "Feb", "Mar", "Apr", "May", "Jun",
                    "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]
    available_months = sorted(pivot.columns)
    ax.set_xticks(range(len(available_months)))
    ax.set_xticklabels([month_labels[m - 1] for m in available_months])

    ax.set_yticks(range(24))
    ax.set_yticklabels([f"{h:02d}:00" for h in range(24)])

    cbar = plt.colorbar(im, ax=ax, label="Average LMP ($/MWh)")
    plt.tight_layout()

    path = OUTPUTS_DIR / "heatmap_by_hour.png"
    fig.savefig(path, dpi=150)
    plt.close(fig)
    logger.info(f"Saved: {path}")


def chart_node_price_distribution(df: pd.DataFrame):
    """Box plot of LMP by node type."""
    if "node_type" not in df.columns:
        logger.warning("No node_type column, skipping distribution chart")
        return

    # Clip extreme outliers for visualization
    df = df.copy()
    q01 = df["lmp"].quantile(0.01)
    q99 = df["lmp"].quantile(0.99)
    df_clipped = df[(df["lmp"] >= q01) & (df["lmp"] <= q99)]

    node_types = sorted(df_clipped["node_type"].unique())
    data = [df_clipped[df_clipped["node_type"] == nt]["lmp"].values
            for nt in node_types]

    fig, ax = plt.subplots(figsize=(10, 6))
    bp = ax.boxplot(data, tick_labels=node_types, patch_artist=True)

    colors = ["#2196F3", "#4CAF50", "#FF9800"]
    for patch, color in zip(bp["boxes"], colors[:len(node_types)]):
        patch.set_facecolor(color)
        patch.set_alpha(0.7)

    ax.set_title("ERCOT LMP Distribution by Node Type", fontsize=16,
                 fontweight="bold")
    ax.set_ylabel("LMP ($/MWh)")
    ax.yaxis.set_major_formatter(ticker.FormatStrFormatter("$%.0f"))
    plt.tight_layout()

    path = OUTPUTS_DIR / "node_price_distribution.png"
    fig.savefig(path, dpi=150)
    plt.close(fig)
    logger.info(f"Saved: {path}")


CHARTS = {
    "avg_lmp": chart_avg_lmp_by_year,
    "negative": chart_negative_price_frequency,
    "duration": chart_price_duration_curve,
    "heatmap": chart_heatmap_by_hour,
    "distribution": chart_node_price_distribution,
}


def main():
    parser = argparse.ArgumentParser(description="Generate ERCOT LMP charts")
    parser.add_argument("--from-db", action="store_true")
    parser.add_argument("--chart", choices=list(CHARTS.keys()),
                        help="Generate specific chart only")
    parser.add_argument("--year", type=int, help="Filter to specific year")

    args = parser.parse_args()

    # Load data
    if args.from_db:
        db = ERCOTDatabase()
        if args.year:
            df = db.query("SELECT * FROM lmp_data WHERE timestamp LIKE ?",
                          (f"{args.year}%",))
        else:
            df = db.query("SELECT * FROM lmp_data")
    else:
        filters = [("year", "=", args.year)] if args.year else None
        df = load_parquet(PROCESSED_DIR, filters=filters)

    if df.empty:
        logger.error("No data available for visualization")
        return

    logger.info(f"Loaded {len(df):,} rows for visualization")

    # Generate charts
    if args.chart:
        CHARTS[args.chart](df)
    else:
        for name, func in CHARTS.items():
            logger.info(f"Generating {name} chart...")
            try:
                func(df)
            except Exception as e:
                logger.error(f"Error generating {name}: {e}")

    logger.info("Done. Charts saved to outputs/")


if __name__ == "__main__":
    main()
