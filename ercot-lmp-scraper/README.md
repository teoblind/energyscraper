# ERCOT LMP Scraper

Downloads historical Locational Marginal Price (LMP) and Settlement Point Price (SPP) data from ERCOT's public systems.

## Data Coverage

- **Historical (2010-present)**: Hub and Load Zone prices via annual files (no auth)
- **Recent (7 days)**: All ~10,000+ nodes via MIS real-time reports (no auth)
- **API (full history)**: All nodes via REST API (free registration at [apiexplorer.ercot.com](https://apiexplorer.ercot.com/))

## Setup

```bash
cd ercot-lmp-scraper
python -m venv venv
source venv/bin/activate
pip install -r requirements.txt
```

## Usage

### Download all historical data (hubs & load zones, 2010-present)

```bash
python -m scripts.download_all --historical-only
```

### Download recent real-time data (all nodes, last 7 days)

```bash
python -m scripts.download_recent
python -m scripts.download_recent --all-nodes  # Include resource nodes
python -m scripts.download_recent --dam        # Include day-ahead
```

### Download everything

```bash
python -m scripts.download_all --to-db  # Also save to SQLite
```

### Download specific year

```bash
python -m scripts.download_all --historical-only --year 2023
```

### View summary statistics

```bash
python -m scripts.summarize
python -m scripts.summarize --year 2024
python -m scripts.summarize --type RTM
```

### Generate charts

```bash
python -m scripts.visualize
python -m scripts.visualize --chart heatmap
```

Charts saved to `outputs/`:
- `avg_lmp_by_year.png` — Annual average LMP trend
- `negative_price_frequency.png` — Negative pricing by year
- `price_duration_curve.png` — Price duration curve
- `heatmap_by_hour.png` — Hour × Month heatmap
- `node_price_distribution.png` — LMP distribution by node type

### Export filtered data

```bash
# Export RTM data for 2024 to CSV
python -m scripts.export --type RTM --year 2024 -o outputs/rtm_2024.csv

# Export specific hub, aggregated daily
python -m scripts.export --node HB_HOUSTON --aggregate daily -o outputs/houston_daily.csv

# Export all hubs to Excel
python -m scripts.export --node-type hub --format excel -o outputs/hubs.xlsx

# Export from SQLite with custom SQL
python -m scripts.export --from-db --sql "SELECT * FROM lmp_data WHERE lmp > 1000"
```

## Project Structure

```
ercot-lmp-scraper/
├── src/
│   ├── config.py       # Paths, URLs, report type definitions
│   ├── scraper.py      # MIS + REST API download logic
│   ├── parser.py       # Parse ZIP/CSV/XLSX → DataFrame → Parquet
│   └── database.py     # SQLite interface
├── scripts/
│   ├── download_all.py     # Full historical download
│   ├── download_recent.py  # Incremental updates (last 7 days)
│   ├── export.py           # Export to CSV/Excel/Parquet
│   ├── summarize.py        # Print summary statistics
│   └── visualize.py        # Generate charts
├── data/
│   ├── raw/            # Downloaded ZIP/CSV files
│   ├── processed/      # Parsed Parquet (partitioned by year/month)
│   ├── ercot_lmp.db    # SQLite database (optional)
│   └── DATA_DICTIONARY.md
├── outputs/            # Charts and exports
├── requirements.txt
└── README.md
```

## Data Storage

- **Parquet** (default): Partitioned by `year/month` for efficient queries
- **SQLite** (optional, `--to-db`): For SQL-based analysis
- **Raw files**: Preserved in `data/raw/` for reprocessing

## ERCOT Data Sources

| Source | Auth | Nodes | History | Granularity |
|--------|------|-------|---------|-------------|
| MIS Annual Files | None | Hubs + Zones (~15) | 2010-present | 15min RTM, hourly DAM |
| MIS Real-Time | None | All (~10,000+) | Last 7 days | 5min / 15min |
| MIS DAM | None | All | Last 31 days | Hourly |
| REST API | Free key | All | Full history | 5min / 15min / hourly |

## Rate Limiting

The scraper is polite by default:
- 1.5s delay between requests
- Proper User-Agent header
- Exponential backoff on failures
- Skips already-downloaded files
