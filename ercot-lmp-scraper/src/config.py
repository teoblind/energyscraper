"""Configuration for ERCOT LMP scraper."""

from pathlib import Path

# === Project paths ===
PROJECT_ROOT = Path(__file__).parent.parent
DATA_DIR = PROJECT_ROOT / "data"
RAW_DIR = DATA_DIR / "raw"
PROCESSED_DIR = DATA_DIR / "processed"
OUTPUTS_DIR = PROJECT_ROOT / "outputs"
DB_PATH = DATA_DIR / "ercot_lmp.db"

for d in [RAW_DIR, PROCESSED_DIR, OUTPUTS_DIR]:
    d.mkdir(parents=True, exist_ok=True)

# === ERCOT MIS endpoints (no auth required) ===
MIS_BASE = "https://www.ercot.com"
DOC_LIST_URL = MIS_BASE + "/misapp/servlets/IceDocListJsonWS"
DOWNLOAD_URL = MIS_BASE + "/misdownload/servlets/mirDownload"

# === Report type IDs ===
REPORT_TYPES = {
    # Historical annual files (full history, hubs + load zones only)
    "hist_dam": {
        "id": "13060",
        "name": "Historical DAM Load Zone and Hub Prices",
        "granularity": "hourly",
        "scope": "hubs_zones",
        "format": "xlsx",
    },
    "hist_rtm": {
        "id": "13061",
        "name": "Historical RTM Load Zone and Hub Prices",
        "granularity": "15min",
        "scope": "hubs_zones",
        "format": "xlsx",
    },
    # Real-time reports (7-day window, all nodes)
    "rt_lmp": {
        "id": "12300",
        "name": "RT LMPs by Resource Nodes, Load Zones & Trading Hubs",
        "granularity": "5min",
        "scope": "all_nodes",
        "format": "csv",
    },
    "rt_spp": {
        "id": "12301",
        "name": "RT SPPs at Resource Nodes, Hubs & Load Zones",
        "granularity": "15min",
        "scope": "all_nodes",
        "format": "csv",
    },
    # DAM reports (31-day window)
    "dam_spp": {
        "id": "12331",
        "name": "DAM Settlement Point Prices",
        "granularity": "hourly",
        "scope": "all_nodes",
        "format": "csv",
    },
}

# === ERCOT REST API (requires free registration) ===
API_BASE = "https://api.ercot.com/api/public-reports"
API_ENDPOINTS = {
    "rt_lmp": "/np6-788-cd/lmp_node_zone_hub",
    "rt_spp": "/np6-905-cd/spp_node_zone_hub",
    "dam_spp": "/np4-190-cd/dam_stlmnt_pnt_prices",
    "dam_lmp": "/np4-183-cd/dam_hourly_lmp",
}

# === Request settings ===
REQUEST_DELAY = 1.5  # seconds between requests
REQUEST_TIMEOUT = 60  # seconds
MAX_RETRIES = 3
RETRY_BACKOFF = 5  # seconds base for exponential backoff
USER_AGENT = "ERCOT-LMP-Scraper/1.0 (Research; github.com/energy-research)"

HEADERS = {
    "User-Agent": USER_AGENT,
    "Accept": "application/json, text/html, */*",
}

# === ERCOT timezone ===
ERCOT_TZ = "US/Central"

# === Historical date range ===
NODAL_MARKET_START = "2010-12-01"  # ERCOT nodal market launch

# === Settlement point types ===
NODE_TYPES = {
    "HB": "Trading Hub",
    "LZ": "Load Zone",
    "RN": "Resource Node",
}

# === Parquet schema columns ===
SCHEMA_COLUMNS = [
    "timestamp",
    "settlement_point",
    "settlement_type",  # DAM or RTM
    "node_type",  # hub, load_zone, resource_node
    "lmp",
    "energy_component",
    "congestion_component",
    "loss_component",
]
