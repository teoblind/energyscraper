#!/usr/bin/env python3
"""Incremental download of recent ERCOT data (last 7-31 days).

Run this on a schedule (e.g., daily cron) to keep data fresh.

Usage:
    python -m scripts.download_recent              # Download last 7 days of RT data
    python -m scripts.download_recent --dam        # Include DAM (31-day window)
    python -m scripts.download_recent --to-db      # Also insert into SQLite
"""

import argparse
import logging
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

from src.config import PROCESSED_DIR
from src.database import ERCOTDatabase
from src.parser import parse_dam_csv, parse_realtime_csv, save_to_parquet
from src.scraper import ERCOTScraper

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
logger = logging.getLogger(__name__)


def main():
    parser = argparse.ArgumentParser(description="Download recent ERCOT data")
    parser.add_argument("--dam", action="store_true",
                        help="Also download DAM data (31-day window)")
    parser.add_argument("--all-nodes", action="store_true",
                        help="Download LMP data with all resource nodes")
    parser.add_argument("--to-db", action="store_true",
                        help="Insert into SQLite database")

    args = parser.parse_args()
    scraper = ERCOTScraper()
    db = ERCOTDatabase() if args.to_db else None

    # Download RT SPP (15-min, hubs + zones + nodes, 7-day window)
    report_types = ["rt_spp"]
    if args.all_nodes:
        report_types.append("rt_lmp")
    if args.dam:
        report_types.append("dam_spp")

    total_rows = 0

    for report_type in report_types:
        logger.info(f"=== Downloading {report_type} ===")
        try:
            paths = scraper.download_report_type(report_type, filename_filter="_csv")
        except Exception as e:
            logger.error(f"Failed to download {report_type}: {e}")
            continue

        for path in paths:
            try:
                if report_type == "dam_spp":
                    df = parse_dam_csv(path)
                else:
                    df = parse_realtime_csv(path)

                if df.empty:
                    continue

                save_to_parquet(df, PROCESSED_DIR)
                if db:
                    db.insert_dataframe(df)

                total_rows += len(df)
                logger.info(f"Processed {path.name}: {len(df):,} rows")

            except Exception as e:
                logger.error(f"Error processing {path.name}: {e}")

    logger.info(f"=== Done. Total rows processed: {total_rows:,} ===")


if __name__ == "__main__":
    main()
