"""
extract/extract_api.py
======================
Step 2 — Extract Layer (REST API Source)

Fetches daily sales data from the REST API (mock or real) with:
  - API key authentication
  - Pagination support
  - Exponential backoff retry
  - Identical output format to extract_csv.py

Usage:
    from extract.extract_api import extract_api
    df = extract_api("2026-01-01")
"""

import sys
import time
from pathlib import Path
from datetime import datetime, date

import requests
import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from utils.logger import get_logger
from utils.config_loader import load_config

logger = get_logger("extract.api")


# ── Retry helper ─────────────────────────────────────────────────────────────
def _get_with_retry(
    url: str,
    headers: dict,
    params: dict,
    timeout: int,
    max_retries: int,
) -> requests.Response:
    """
    GET request with exponential backoff.
    Raises requests.HTTPError on final failure.
    """
    delay = 2
    for attempt in range(1, max_retries + 1):
        try:
            resp = requests.get(url, headers=headers, params=params, timeout=timeout)
            resp.raise_for_status()
            return resp
        except requests.exceptions.Timeout:
            logger.warning(f"Attempt {attempt}/{max_retries}: Request timed out")
        except requests.exceptions.ConnectionError:
            logger.warning(f"Attempt {attempt}/{max_retries}: Connection error")
        except requests.HTTPError as e:
            logger.error(f"HTTP error {e.response.status_code}: {e.response.text}")
            if e.response.status_code in (400, 401, 403, 404):
                raise  # Don't retry client errors
        if attempt < max_retries:
            logger.info(f"Retrying in {delay}s…")
            time.sleep(delay)
            delay *= 2

    raise RuntimeError(f"Failed to fetch {url} after {max_retries} attempts")


def extract_api(
    sale_date: str,
    base_url: str  = None,
    api_key: str   = None,
    page_size: int = 1000,
) -> pd.DataFrame:
    """
    Extract sales data for a given date from the REST API.

    Parameters
    ----------
    sale_date : Date string "YYYY-MM-DD"
    base_url  : Override for API base URL
    api_key   : Override for API key
    page_size : Records per API page

    Returns
    -------
    pd.DataFrame with raw extracted data + metadata columns
    """
    cfg     = load_config()
    api_cfg = cfg["api"]

    url     = (base_url or api_cfg["base_url"]) + api_cfg["endpoint"]
    key     = api_key   or api_cfg["api_key"]
    timeout = int(api_cfg["timeout_sec"])
    retries = int(api_cfg["max_retries"])

    headers = {
        "X-API-Key":    key,
        "Accept":       "application/json",
        "Content-Type": "application/json",
    }

    logger.info(f"🌐 Fetching from API: {url}  (date={sale_date})")

    # ── Paginated fetch ───────────────────────────────────────────────────────
    all_records = []
    offset      = 0
    total       = None

    while True:
        params = {
            "date":   sale_date,
            "limit":  page_size,
            "offset": offset,
        }

        resp    = _get_with_retry(url, headers, params, timeout, retries)
        payload = resp.json()

        records = payload.get("data", [])
        if total is None:
            total = payload.get("total", len(records))

        all_records.extend(records)
        logger.debug(f"  Page fetched: offset={offset}, got={len(records)}")

        offset += page_size
        if offset >= total:
            break

    if not all_records:
        logger.warning(f"API returned 0 records for date={sale_date}")
        return pd.DataFrame()

    df = pd.DataFrame(all_records)

    # Ensure all expected columns exist
    expected = ["Order_ID","Customer_ID","Product","Quantity","Price",
                "Discount","Order_Date","City","Payment_Mode"]
    for col in expected:
        if col not in df.columns:
            df[col] = None
            logger.warning(f"Column '{col}' missing in API response; filled with None")

    # Add pipeline metadata
    df["_source_file"]  = f"api_{sale_date}"
    df["_extracted_at"] = datetime.now().isoformat()
    df["_sale_date"]    = sale_date
    df["_source_type"]  = "api"

    logger.info(
        f"✅ API extraction complete: {len(df):,} rows for {sale_date} "
        f"(total advertised: {total})"
    )
    return df


# ── CLI ───────────────────────────────────────────────────────────────────────
if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument("--date",  default=date.today().strftime("%Y-%m-%d"))
    parser.add_argument("--url",   default=None, help="Override base URL")
    parser.add_argument("--key",   default=None, help="Override API key")
    args = parser.parse_args()

    result = extract_api(args.date, base_url=args.url, api_key=args.key)
    if not result.empty:
        print(result.head(10).to_string())
        print(f"\nShape: {result.shape}")
    else:
        print("No data returned from API")
