"""SQLite database interface for ERCOT LMP data."""

import logging
import sqlite3
from pathlib import Path

import pandas as pd

from .config import DB_PATH

logger = logging.getLogger(__name__)

CREATE_TABLE_SQL = """
CREATE TABLE IF NOT EXISTS lmp_data (
    timestamp TEXT NOT NULL,
    settlement_point TEXT NOT NULL,
    settlement_type TEXT NOT NULL,
    node_type TEXT,
    lmp REAL,
    energy_component REAL,
    congestion_component REAL,
    loss_component REAL,
    PRIMARY KEY (timestamp, settlement_point, settlement_type)
);
"""

CREATE_INDEXES_SQL = [
    "CREATE INDEX IF NOT EXISTS idx_timestamp ON lmp_data (timestamp);",
    "CREATE INDEX IF NOT EXISTS idx_settlement_point ON lmp_data (settlement_point);",
    "CREATE INDEX IF NOT EXISTS idx_settlement_type ON lmp_data (settlement_type);",
    "CREATE INDEX IF NOT EXISTS idx_node_type ON lmp_data (node_type);",
    "CREATE INDEX IF NOT EXISTS idx_ts_sp ON lmp_data (timestamp, settlement_point);",
]


class ERCOTDatabase:
    """SQLite wrapper for ERCOT LMP data."""

    def __init__(self, db_path: Path | None = None):
        self.db_path = db_path or DB_PATH
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_db()

    def _init_db(self):
        with sqlite3.connect(self.db_path) as conn:
            conn.execute(CREATE_TABLE_SQL)
            for idx_sql in CREATE_INDEXES_SQL:
                conn.execute(idx_sql)
            conn.commit()
        logger.info(f"Database initialized at {self.db_path}")

    def insert_dataframe(self, df: pd.DataFrame, chunk_size: int = 10000):
        """Insert DataFrame into the database (upsert on conflict)."""
        if df.empty:
            return

        # Ensure timestamp is string for SQLite
        df = df.copy()
        if "timestamp" in df.columns:
            df["timestamp"] = df["timestamp"].astype(str)

        cols = [
            "timestamp", "settlement_point", "settlement_type", "node_type",
            "lmp", "energy_component", "congestion_component", "loss_component",
        ]
        available = [c for c in cols if c in df.columns]
        df = df[available]

        placeholders = ", ".join(["?"] * len(available))
        col_names = ", ".join(available)
        sql = f"""
            INSERT OR REPLACE INTO lmp_data ({col_names})
            VALUES ({placeholders})
        """

        with sqlite3.connect(self.db_path) as conn:
            total = 0
            for i in range(0, len(df), chunk_size):
                chunk = df.iloc[i:i + chunk_size]
                conn.executemany(sql, chunk.values.tolist())
                total += len(chunk)
                if total % 100000 == 0:
                    logger.info(f"Inserted {total:,} / {len(df):,} rows")
            conn.commit()

        logger.info(f"Inserted {len(df):,} rows into database")

    def query(self, sql: str, params: tuple = ()) -> pd.DataFrame:
        """Run a SQL query and return DataFrame."""
        with sqlite3.connect(self.db_path) as conn:
            return pd.read_sql_query(sql, conn, params=params)

    def get_date_range(self) -> tuple[str, str]:
        """Get the min and max timestamps in the database."""
        result = self.query(
            "SELECT MIN(timestamp) as min_ts, MAX(timestamp) as max_ts FROM lmp_data"
        )
        return result.iloc[0]["min_ts"], result.iloc[0]["max_ts"]

    def get_row_count(self) -> int:
        result = self.query("SELECT COUNT(*) as cnt FROM lmp_data")
        return result.iloc[0]["cnt"]

    def get_unique_nodes(self) -> list[str]:
        result = self.query(
            "SELECT DISTINCT settlement_point FROM lmp_data ORDER BY settlement_point"
        )
        return result["settlement_point"].tolist()

    def get_summary_stats(self) -> dict:
        """Get overview statistics."""
        stats = {}
        stats["total_rows"] = self.get_row_count()

        date_range = self.get_date_range()
        stats["min_date"] = date_range[0]
        stats["max_date"] = date_range[1]

        nodes = self.query(
            "SELECT COUNT(DISTINCT settlement_point) as cnt FROM lmp_data"
        )
        stats["unique_nodes"] = nodes.iloc[0]["cnt"]

        types = self.query(
            "SELECT node_type, COUNT(*) as cnt FROM lmp_data GROUP BY node_type"
        )
        stats["by_node_type"] = dict(zip(types["node_type"], types["cnt"]))

        stypes = self.query(
            "SELECT settlement_type, COUNT(*) as cnt FROM lmp_data GROUP BY settlement_type"
        )
        stats["by_settlement_type"] = dict(zip(stypes["settlement_type"], stypes["cnt"]))

        return stats
