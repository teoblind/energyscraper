"""ERCOT data downloader — fetches reports from MIS and REST API."""

import json
import logging
import time
from pathlib import Path

import requests

from .config import (
    DOC_LIST_URL,
    DOWNLOAD_URL,
    HEADERS,
    MAX_RETRIES,
    RAW_DIR,
    REPORT_TYPES,
    REQUEST_DELAY,
    REQUEST_TIMEOUT,
    RETRY_BACKOFF,
)

logger = logging.getLogger(__name__)


class ERCOTScraper:
    """Downloads ERCOT reports from the MIS system (no auth required)."""

    def __init__(self, raw_dir: Path | None = None):
        self.raw_dir = raw_dir or RAW_DIR
        self.raw_dir.mkdir(parents=True, exist_ok=True)
        self.session = requests.Session()
        self.session.headers.update(HEADERS)

    def _request_with_retry(self, url: str, params: dict | None = None,
                            stream: bool = False) -> requests.Response:
        """Make request with exponential backoff retry."""
        for attempt in range(MAX_RETRIES):
            try:
                resp = self.session.get(
                    url, params=params, timeout=REQUEST_TIMEOUT, stream=stream
                )
                resp.raise_for_status()
                return resp
            except requests.RequestException as e:
                wait = RETRY_BACKOFF * (2 ** attempt)
                if attempt < MAX_RETRIES - 1:
                    logger.warning(f"Request failed ({e}), retrying in {wait}s...")
                    time.sleep(wait)
                else:
                    raise
        raise RuntimeError("Unreachable")

    def list_documents(self, report_type_key: str) -> list[dict]:
        """List available documents for a report type from MIS."""
        report = REPORT_TYPES[report_type_key]
        report_id = report["id"]

        params = {
            "reportTypeId": report_id,
            "_": str(int(time.time() * 1000)),
        }

        logger.info(f"Listing documents for {report['name']} (ID: {report_id})")
        resp = self._request_with_retry(DOC_LIST_URL, params=params)

        data = resp.json()
        doc_list = data.get("ListDocsByRptTypeRes", {}).get("DocumentList", [])

        documents = []
        for item in doc_list:
            doc = item.get("Document", item)
            documents.append({
                "doc_id": doc.get("DocID"),
                "friendly_name": doc.get("FriendlyName", ""),
                "constructed_name": doc.get("ConstructedName", ""),
                "publish_date": doc.get("PublishDate", ""),
                "content_size": doc.get("ContentSize", ""),
                "extension": doc.get("Extension", "zip"),
                "report_type_id": report_id,
            })

        logger.info(f"Found {len(documents)} documents")
        return documents

    def download_document(self, doc_id: str, filename: str,
                          subdir: str = "") -> Path:
        """Download a single document by DocID."""
        save_dir = self.raw_dir / subdir if subdir else self.raw_dir
        save_dir.mkdir(parents=True, exist_ok=True)
        save_path = save_dir / filename

        if save_path.exists():
            logger.info(f"Already downloaded: {filename}")
            return save_path

        logger.info(f"Downloading {filename} (DocID: {doc_id})")
        resp = self._request_with_retry(
            DOWNLOAD_URL,
            params={"doclookupId": doc_id},
            stream=True,
        )

        with open(save_path, "wb") as f:
            for chunk in resp.iter_content(chunk_size=8192):
                f.write(chunk)

        logger.info(f"Saved: {save_path} ({save_path.stat().st_size:,} bytes)")
        time.sleep(REQUEST_DELAY)
        return save_path

    def download_report_type(self, report_type_key: str,
                             filename_filter: str | None = None) -> list[Path]:
        """Download all available documents for a report type."""
        documents = self.list_documents(report_type_key)
        downloaded = []

        for doc in documents:
            fname = doc["friendly_name"] or doc["constructed_name"]
            if not fname:
                fname = f"doc_{doc['doc_id']}.zip"
            if not fname.endswith(".zip"):
                fname += ".zip"

            if filename_filter and filename_filter not in fname:
                continue

            path = self.download_document(
                doc["doc_id"], fname, subdir=report_type_key
            )
            downloaded.append(path)

        return downloaded

    def download_historical_annual(self, market: str = "both") -> list[Path]:
        """Download historical annual files (2010-present).

        Args:
            market: "dam", "rtm", or "both"
        """
        downloaded = []
        keys = []
        if market in ("dam", "both"):
            keys.append("hist_dam")
        if market in ("rtm", "both"):
            keys.append("hist_rtm")

        for key in keys:
            paths = self.download_report_type(key)
            downloaded.extend(paths)

        return downloaded

    def download_recent_realtime(self, report_type: str = "rt_spp") -> list[Path]:
        """Download recent real-time data (last 7 days from MIS)."""
        return self.download_report_type(report_type, filename_filter="_csv")


class ERCOTAPIScraper:
    """Downloads ERCOT data via the REST API (requires free registration).

    To use:
    1. Register at https://apiexplorer.ercot.com/
    2. Get subscription key
    3. Pass credentials to constructor
    """

    TOKEN_URL = (
        "https://ercotb2c.b2clogin.com/ercotb2c.onmicrosoft.com/"
        "B2C_1_PUBAPI-ROPC-FLOW/oauth2/v2.0/token"
    )
    API_BASE = "https://api.ercot.com/api/public-reports"

    def __init__(self, username: str, password: str, subscription_key: str,
                 raw_dir: Path | None = None):
        self.username = username
        self.password = password
        self.subscription_key = subscription_key
        self.raw_dir = raw_dir or RAW_DIR / "api"
        self.raw_dir.mkdir(parents=True, exist_ok=True)
        self.session = requests.Session()
        self.token = None
        self.token_expiry = 0

    def authenticate(self):
        """Get OAuth token via ROPC flow."""
        data = {
            "grant_type": "password",
            "username": self.username,
            "password": self.password,
            "scope": "openid fec253ea-0d06-4272-a5e6-b478baeecd70 offline_access",
            "client_id": "fec253ea-0d06-4272-a5e6-b478baeecd70",
            "response_type": "id_token",
        }
        resp = requests.post(self.TOKEN_URL, data=data, timeout=30)
        resp.raise_for_status()
        token_data = resp.json()
        self.token = token_data["id_token"]
        self.token_expiry = time.time() + token_data.get("expires_in", 3600) - 60
        logger.info("Authenticated with ERCOT API")

    def _ensure_auth(self):
        if not self.token or time.time() >= self.token_expiry:
            self.authenticate()

    def _api_headers(self) -> dict:
        self._ensure_auth()
        return {
            "Authorization": f"Bearer {self.token}",
            "Ocp-Apim-Subscription-Key": self.subscription_key,
            "User-Agent": HEADERS["User-Agent"],
        }

    def query_spp(self, endpoint: str, date_from: str, date_to: str,
                  settlement_point: str | None = None,
                  page: int = 1, size: int = 100000) -> dict:
        """Query SPP/LMP data from the API.

        Args:
            endpoint: API path (e.g., "/np6-905-cd/spp_node_zone_hub")
            date_from: Start date YYYY-MM-DD
            date_to: End date YYYY-MM-DD
            settlement_point: Optional filter (e.g., "HB_HOUSTON")
            page: Page number
            size: Results per page
        """
        params = {
            "deliveryDateFrom": date_from,
            "deliveryDateTo": date_to,
            "page": page,
            "size": size,
        }
        if settlement_point:
            params["settlementPoint"] = settlement_point

        url = self.API_BASE + endpoint
        resp = requests.get(url, headers=self._api_headers(),
                            params=params, timeout=REQUEST_TIMEOUT)
        resp.raise_for_status()
        time.sleep(REQUEST_DELAY)
        return resp.json()

    def download_spp_range(self, endpoint: str, date_from: str, date_to: str,
                           settlement_point: str | None = None) -> list[dict]:
        """Download all pages of SPP data for a date range."""
        all_data = []
        page = 1

        while True:
            logger.info(f"Fetching page {page} ({date_from} to {date_to})")
            result = self.query_spp(endpoint, date_from, date_to,
                                    settlement_point, page=page)

            records = result.get("data", [])
            if not records:
                break

            all_data.extend(records)
            page += 1

            total = result.get("_meta", {}).get("totalRecords", 0)
            if len(all_data) >= total:
                break

        logger.info(f"Downloaded {len(all_data)} records")
        return all_data
