#!/usr/bin/env python3
"""Download all available historical ERCOT LMP data.

This script downloads:
1. Historical annual files (2010-present) for hubs & load zones
2. Recent real-time data (last 7 days) for all nodes

Usage:
    python -m scripts.download_all                    # Download everything
    python -m scripts.download_all --historical-only  # Only annual files
    python -m scripts.download_all --recent-only      # Only last 7 days
    python -m scripts.download_all --parse            # Download and parse
    python -m scripts.download_all --year 2023        # Only specific year
"""

import argparse
import logging
import sys
from pathlib import Path

# Add project root to path
sys.path.insert(0, str(Path(__file__).parent.parent))

from src.config import PROCESSED_DIR, RAW_DIR
from src.database import ERCOTDatabase
from src.parser import (
    parse_dam_csv,
    parse_historical_dam,
    parse_historical_rtm,
    parse_realtime_csv,
    save_to_parquet,
)
from src.scraper import ERCOTScraper

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    handlers=[
        logging.StreamHandler(),
        logging.FileHandler(Path(__file__).parent.parent / "data" / "download.log"),
    ],
)
logger = logging.getLogger(__name__)


def download_and_parse_historical(scraper: ERCOTScraper, market: str = "both",
                                   year_filter: int | None = None,
                                   to_db: bool = False):
    """Download and parse historical annual files."""
    logger.info(f"=== Downloading historical {market.upper()} data ===")
    paths = scraper.download_historical_annual(market=market)

    if not paths:
        logger.warning("No historical files downloaded")
        return

    logger.info(f"Downloaded {len(paths)} files, parsing...")

    db = ERCOTDatabase() if to_db else None

    for path in paths:
        # Filter by year if specified
        if year_filter and str(year_filter) not in path.name:
            continue

        try:
            if "DAMLZHBSPP" in path.name or "dam" in path.name.lower():
                df = parse_historical_dam(path)
            elif "RTMLZHBSPP" in path.name or "rtm" in path.name.lower():
                df = parse_historical_rtm(path)
            else:
                logger.warning(f"Unknown file type: {path.name}")
                continue

            if df.empty:
                logger.warning(f"No data parsed from {path.name}")
                continue

            logger.info(f"Parsed {len(df):,} rows from {path.name}")

            # Save to parquet
            save_to_parquet(df, PROCESSED_DIR)

            # Optionally save to SQLite
            if db:
                db.insert_dataframe(df)

        except Exception as e:
            logger.error(f"Error parsing {path.name}: {e}")
            continue


def download_and_parse_recent(scraper: ERCOTScraper, to_db: bool = False):
    """Download and parse recent real-time data."""
    logger.info("=== Downloading recent real-time SPP data ===")

    for report_type in ["rt_spp", "rt_lmp", "dam_spp"]:
        logger.info(f"--- {report_type} ---")
        try:
            paths = scraper.download_report_type(report_type, filename_filter="_csv")
        except Exception as e:
            logger.error(f"Error downloading {report_type}: {e}")
            continue

        if not paths:
            logger.info(f"No files for {report_type}")
            continue

        db = ERCOTDatabase() if to_db else None

        for path in paths:
            try:
                if report_type == "dam_spp":
                    df = parse_dam_csv(path)
                else:
                    df = parse_realtime_csv(path)

                if df.empty:
                    continue

                logger.info(f"Parsed {len(df):,} rows from {path.name}")
                save_to_parquet(df, PROCESSED_DIR)

                if db:
                    db.insert_dataframe(df)

            except Exception as e:
                logger.error(f"Error parsing {path.name}: {e}")


def main():
    parser = argparse.ArgumentParser(description="Download ERCOT LMP data")
    parser.add_argument("--historical-only", action="store_true",
                        help="Only download historical annual files")
    parser.add_argument("--recent-only", action="store_true",
                        help="Only download recent 7-day data")
    parser.add_argument("--market", choices=["dam", "rtm", "both"], default="both",
                        help="Which market to download (default: both)")
    parser.add_argument("--year", type=int, help="Filter to specific year")
    parser.add_argument("--parse", action="store_true", default=True,
                        help="Parse after downloading (default: True)")
    parser.add_argument("--to-db", action="store_true",
                        help="Also insert into SQLite database")
    parser.add_argument("--download-only", action="store_true",
                        help="Download without parsing")

    args = parser.parse_args()
    scraper = ERCOTScraper()

    if args.download_only:
        if not args.recent_only:
            scraper.download_historical_annual(market=args.market)
        if not args.historical_only:
            for rt in ["rt_spp", "dam_spp"]:
                scraper.download_report_type(rt, filename_filter="_csv")
        return

    if not args.recent_only:
        download_and_parse_historical(
            scraper, market=args.market, year_filter=args.year, to_db=args.to_db
        )

    if not args.historical_only:
        download_and_parse_recent(scraper, to_db=args.to_db)

    # Print summary
    logger.info("=== Download complete ===")
    raw_count = sum(1 for _ in RAW_DIR.rglob("*.zip"))
    logger.info(f"Raw files: {raw_count}")

    if PROCESSED_DIR.exists():
        parquet_files = list(PROCESSED_DIR.rglob("*.parquet"))
        logger.info(f"Parquet files: {len(parquet_files)}")


if __name__ == "__main__":
    main()
