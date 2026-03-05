"""Parse downloaded ERCOT files (ZIP/CSV/XLSX) into DataFrames."""

import io
import logging
import zipfile
from pathlib import Path

import pandas as pd
import pytz

from .config import ERCOT_TZ, PROCESSED_DIR

logger = logging.getLogger(__name__)

ERCOT_PYTZ = pytz.timezone(ERCOT_TZ)


def extract_zip(zip_path: Path) -> list[tuple[str, bytes]]:
    """Extract all files from a ZIP archive."""
    files = []
    with zipfile.ZipFile(zip_path, "r") as zf:
        for name in zf.namelist():
            if name.startswith("__MACOSX") or name.startswith("."):
                continue
            files.append((name, zf.read(name)))
    return files


def classify_node_type(name: str) -> str:
    """Classify a settlement point by its name prefix."""
    if name.startswith("HB_"):
        return "hub"
    elif name.startswith("LZ_"):
        return "load_zone"
    else:
        return "resource_node"


def parse_historical_rtm(zip_path: Path) -> pd.DataFrame:
    """Parse historical RTM annual file (report 13061).

    These are ZIP files containing an XLSX with columns like:
    Delivery Date, Delivery Hour, Delivery Interval, Repeated Hour Flag,
    Settlement Point Name, Settlement Point Type, Settlement Point Price
    """
    logger.info(f"Parsing historical RTM: {zip_path.name}")

    files = extract_zip(zip_path)
    dfs = []

    for name, data in files:
        ext = name.lower().split(".")[-1]
        if ext in ("xlsx", "xls"):
            # ERCOT annual files have one sheet per month
            xl = pd.ExcelFile(io.BytesIO(data))
            for sheet in xl.sheet_names:
                df = xl.parse(sheet)
                dfs.append(df)
        elif ext == "csv":
            df = pd.read_csv(io.BytesIO(data))
            dfs.append(df)
        else:
            logger.warning(f"Skipping unknown format: {name}")
            continue

    if not dfs:
        logger.warning(f"No parseable files in {zip_path.name}")
        return pd.DataFrame()

    df = pd.concat(dfs, ignore_index=True)
    df = _normalize_spp_columns(df, settlement_type="RTM")
    return df


def parse_historical_dam(zip_path: Path) -> pd.DataFrame:
    """Parse historical DAM annual file (report 13060).

    Similar structure to RTM but hourly intervals.
    """
    logger.info(f"Parsing historical DAM: {zip_path.name}")

    files = extract_zip(zip_path)
    dfs = []

    for name, data in files:
        ext = name.lower().split(".")[-1]
        if ext in ("xlsx", "xls"):
            xl = pd.ExcelFile(io.BytesIO(data))
            for sheet in xl.sheet_names:
                df = xl.parse(sheet)
                dfs.append(df)
        elif ext == "csv":
            df = pd.read_csv(io.BytesIO(data))
            dfs.append(df)
        else:
            continue

    if not dfs:
        return pd.DataFrame()

    df = pd.concat(dfs, ignore_index=True)
    df = _normalize_spp_columns(df, settlement_type="DAM")
    return df


def parse_realtime_csv(zip_path: Path) -> pd.DataFrame:
    """Parse real-time SPP/LMP CSV from MIS (reports 12300/12301).

    These contain all nodes with columns:
    DeliveryDate, DeliveryHour, DeliveryInterval, RepeatedHourFlag,
    SettlementPointName, SettlementPointType, SettlementPointPrice,
    LMP, ENERGY, CONGESTION, LOSS (for LMP reports)
    """
    logger.info(f"Parsing real-time CSV: {zip_path.name}")

    files = extract_zip(zip_path)
    dfs = []

    for name, data in files:
        if name.lower().endswith(".csv"):
            df = pd.read_csv(io.BytesIO(data))
            dfs.append(df)

    if not dfs:
        return pd.DataFrame()

    df = pd.concat(dfs, ignore_index=True)
    df = _normalize_lmp_columns(df)
    return df


def parse_dam_csv(zip_path: Path) -> pd.DataFrame:
    """Parse DAM settlement point price CSV (report 12331)."""
    logger.info(f"Parsing DAM CSV: {zip_path.name}")

    files = extract_zip(zip_path)
    dfs = []

    for name, data in files:
        if name.lower().endswith(".csv"):
            df = pd.read_csv(io.BytesIO(data))
            dfs.append(df)

    if not dfs:
        return pd.DataFrame()

    df = pd.concat(dfs, ignore_index=True)
    df = _normalize_spp_columns(df, settlement_type="DAM")
    return df


def _normalize_spp_columns(df: pd.DataFrame,
                            settlement_type: str) -> pd.DataFrame:
    """Normalize column names and build timestamp for SPP data."""
    # Standardize column names (ERCOT varies capitalization/spacing)
    col_map = {}
    for col in df.columns:
        cl = col.strip().lower().replace(" ", "_")
        if "delivery_date" in cl or "deliverydate" in cl:
            col_map[col] = "delivery_date"
        elif "hour_ending" in cl or "hourending" in cl:
            col_map[col] = "delivery_hour"
        elif "delivery_hour" in cl or "deliveryhour" in cl:
            col_map[col] = "delivery_hour"
        elif "delivery_interval" in cl or "deliveryinterval" in cl:
            col_map[col] = "delivery_interval"
        elif "repeated_hour" in cl or "repeatedhour" in cl or cl in ("dstflag", "dst_flag"):
            col_map[col] = "repeated_hour_flag"
        elif cl in ("settlement_point", "settlementpoint") or "settlement_point_name" in cl or "settlementpointname" in cl:
            col_map[col] = "settlement_point"
        elif "settlement_point_type" in cl or "settlementpointtype" in cl:
            col_map[col] = "settlement_point_type"
        elif "settlement_point_price" in cl or "settlementpointprice" in cl or cl == "price":
            col_map[col] = "lmp"

    df = df.rename(columns=col_map)

    # Drop rows with critical NaN values (corrupted rows in some XLSX files)
    critical_cols = [c for c in ["delivery_date", "delivery_hour", "delivery_interval",
                                  "settlement_point", "lmp"] if c in df.columns]
    if critical_cols:
        before = len(df)
        df = df.dropna(subset=[c for c in critical_cols if c in df.columns], how="any")
        dropped = before - len(df)
        if dropped:
            logger.info(f"Dropped {dropped} rows with NaN in critical columns")

    # Build timestamp from delivery date + hour + interval
    if "delivery_date" in df.columns:
        df["delivery_date"] = pd.to_datetime(df["delivery_date"], errors="coerce")
        df = df.dropna(subset=["delivery_date"])

        if "delivery_hour" in df.columns:
            # ERCOT hours are 1-24 (or "01:00"-"24:00"), convert to 0-23
            hour_val = df["delivery_hour"].astype(str).str.replace(":00", "", regex=False)
            df["hour"] = pd.to_numeric(hour_val, errors="coerce").fillna(1).astype(int) - 1
        else:
            df["hour"] = 0

        if "delivery_interval" in df.columns:
            # Intervals are 1-4 for 15-min (each = 15 min within the hour)
            df["minute"] = pd.to_numeric(df["delivery_interval"], errors="coerce").fillna(1).astype(int) - 1
            df["minute"] = df["minute"] * 15
        else:
            df["minute"] = 0

        df["timestamp"] = (
            df["delivery_date"]
            + pd.to_timedelta(df["hour"], unit="h")
            + pd.to_timedelta(df["minute"], unit="m")
        )

        df.drop(columns=["delivery_date", "hour", "minute",
                          "delivery_hour", "delivery_interval"],
                errors="ignore", inplace=True)

    # Add settlement type
    df["settlement_type"] = settlement_type

    # Classify node type
    if "settlement_point" in df.columns:
        df["node_type"] = df["settlement_point"].apply(classify_node_type)

    # Ensure LMP is numeric
    if "lmp" in df.columns:
        df["lmp"] = pd.to_numeric(df["lmp"], errors="coerce")

    # Fill component columns if missing
    for col in ["energy_component", "congestion_component", "loss_component"]:
        if col not in df.columns:
            df[col] = None

    # Select and order final columns
    keep = [
        "timestamp", "settlement_point", "settlement_type", "node_type",
        "lmp", "energy_component", "congestion_component", "loss_component",
    ]
    extra = [c for c in df.columns if c == "repeated_hour_flag"]
    keep.extend(extra)

    available = [c for c in keep if c in df.columns]
    df = df[available].copy()

    return df


def _normalize_lmp_columns(df: pd.DataFrame) -> pd.DataFrame:
    """Normalize column names for real-time LMP data (report 12300)."""
    col_map = {}
    for col in df.columns:
        cl = col.strip().lower().replace(" ", "_")
        if "sced_timestamp" in cl or "scedtimestamp" in cl:
            col_map[col] = "sced_timestamp"
        elif "delivery_date" in cl or "deliverydate" in cl:
            col_map[col] = "delivery_date"
        elif "delivery_hour" in cl or "deliveryhour" in cl:
            col_map[col] = "delivery_hour"
        elif "delivery_interval" in cl or "deliveryinterval" in cl:
            col_map[col] = "delivery_interval"
        elif "repeated_hour" in cl or "repeatedhour" in cl:
            col_map[col] = "repeated_hour_flag"
        elif "settlement_point_name" in cl or "settlementpointname" in cl or "settlement_point" == cl:
            col_map[col] = "settlement_point"
        elif "settlement_point_type" in cl or "settlementpointtype" in cl:
            col_map[col] = "settlement_point_type"
        elif cl in ("lmp",):
            col_map[col] = "lmp"
        elif "settlement_point_price" in cl or "settlementpointprice" in cl:
            col_map[col] = "lmp"
        elif cl == "energy" or "energy_price" in cl:
            col_map[col] = "energy_component"
        elif cl == "congestion" or "congestion_price" in cl:
            col_map[col] = "congestion_component"
        elif cl == "loss" or "loss_price" in cl:
            col_map[col] = "loss_component"

    df = df.rename(columns=col_map)

    # Build timestamp
    if "sced_timestamp" in df.columns:
        df["timestamp"] = pd.to_datetime(df["sced_timestamp"])
        df.drop(columns=["sced_timestamp"], inplace=True)
    elif "delivery_date" in df.columns:
        df["delivery_date"] = pd.to_datetime(df["delivery_date"])
        hour = df.get("delivery_hour", pd.Series(1, index=df.index)).astype(int) - 1
        interval = df.get("delivery_interval", pd.Series(1, index=df.index)).astype(int) - 1
        df["timestamp"] = (
            df["delivery_date"]
            + pd.to_timedelta(hour, unit="h")
            + pd.to_timedelta(interval * 15, unit="m")
        )
        df.drop(columns=["delivery_date", "delivery_hour", "delivery_interval"],
                errors="ignore", inplace=True)

    df["settlement_type"] = "RTM"

    if "settlement_point" in df.columns:
        df["node_type"] = df["settlement_point"].apply(classify_node_type)

    for col in ["lmp", "energy_component", "congestion_component", "loss_component"]:
        if col in df.columns:
            df[col] = pd.to_numeric(df[col], errors="coerce")
        else:
            df[col] = None

    keep = [
        "timestamp", "settlement_point", "settlement_type", "node_type",
        "lmp", "energy_component", "congestion_component", "loss_component",
    ]
    extra = [c for c in df.columns if c == "repeated_hour_flag"]
    keep.extend(extra)

    available = [c for c in keep if c in df.columns]
    return df[available].copy()


def save_to_parquet(df: pd.DataFrame, output_dir: Path | None = None,
                    partition_cols: list[str] | None = None) -> list[Path]:
    """Save DataFrame to partitioned Parquet files.

    Default partitioning: year/month
    """
    if df.empty:
        logger.warning("Empty DataFrame, nothing to save")
        return []

    output_dir = output_dir or PROCESSED_DIR

    if partition_cols is None:
        # Add year/month columns for partitioning
        if "timestamp" in df.columns:
            df = df.copy()
            df["year"] = df["timestamp"].dt.year
            df["month"] = df["timestamp"].dt.month
            partition_cols = ["year", "month"]

    output_dir.mkdir(parents=True, exist_ok=True)

    if partition_cols:
        df.to_parquet(
            output_dir,
            engine="pyarrow",
            partition_cols=partition_cols,
            index=False,
            existing_data_behavior="overwrite_or_ignore",
        )
        logger.info(f"Saved {len(df):,} rows to {output_dir} "
                     f"(partitioned by {partition_cols})")
    else:
        path = output_dir / "data.parquet"
        df.to_parquet(path, engine="pyarrow", index=False)
        logger.info(f"Saved {len(df):,} rows to {path}")

    return [output_dir]


def load_parquet(data_dir: Path | None = None,
                 filters: list | None = None) -> pd.DataFrame:
    """Load Parquet data with optional filters.

    Args:
        data_dir: Path to partitioned parquet directory
        filters: PyArrow-style filters, e.g.:
            [("year", "=", 2024), ("settlement_type", "=", "RTM")]
    """
    data_dir = data_dir or PROCESSED_DIR

    if not data_dir.exists():
        return pd.DataFrame()

    df = pd.read_parquet(data_dir, engine="pyarrow", filters=filters)
    return df
