"""
extract/extract_csv.py
======================
Step 2 — Extract Layer (CSV Source)

Reads the daily sales CSV from data/raw/, stores a timestamped copy in
the landing zone, and returns a pandas DataFrame for downstream processing.

Usage:
    from extract.extract_csv import extract_csv
    df = extract_csv("2026-01-01")
"""

import sys
import shutil
from pathlib import Path
from datetime import datetime, date

import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from utils.logger import get_logger
from utils.config_loader import load_config

logger = get_logger("extract.csv")

# Expected column dtypes for initial read
_DTYPE_MAP = {
    "Order_ID":    str,
    "Customer_ID": str,
    "Product":     str,
    "Quantity":    str,   # read as str first; clean later
    "Price":       str,
    "Discount":    str,
    "Order_Date":  str,
    "City":        str,
    "Payment_Mode": str,
}


def _resolve_filepath(sale_date_str: str, raw_dir: Path) -> Path:
    """Build expected filename: sales_YYYY_MM_DD.csv"""
    date_slug = sale_date_str.replace("-", "_")
    return raw_dir / f"sales_{date_slug}.csv"


def _make_landing_copy(src: Path, landing_dir: Path) -> Path:
    """
    Copy raw file to landing zone with a timestamp suffix.
    This preserves the original data before any processing.
    """
    landing_dir.mkdir(parents=True, exist_ok=True)
    ts   = datetime.now().strftime("%Y%m%d_%H%M%S")
    dest = landing_dir / f"{src.stem}_landed_{ts}{src.suffix}"
    shutil.copy2(src, dest)
    logger.debug(f"Landing copy saved → {dest.name}")
    return dest


def extract_csv(
    sale_date: str,
    raw_dir: str = None,
    landing_dir: str = None,
) -> pd.DataFrame:
    """
    Extract sales data from a CSV file for the given date.

    Parameters
    ----------
    sale_date   : Date string "YYYY-MM-DD"
    raw_dir     : Override for data/raw directory
    landing_dir : Override for landing zone directory

    Returns
    -------
    pd.DataFrame with raw extracted data + metadata columns:
        _source_file, _extracted_at, _sale_date
    """
    cfg = load_config()

    raw_path     = Path(raw_dir     or cfg["paths"]["raw_data"])
    landing_path = Path(landing_dir or cfg["paths"]["raw_data"]) / "landed"

    filepath = _resolve_filepath(sale_date, raw_path)

    if not filepath.exists():
        raise FileNotFoundError(
            f"[CSV Extractor] No file found for date {sale_date}: {filepath}"
        )

    logger.info(f"📂 Reading CSV: {filepath.name}  ({filepath.stat().st_size / 1024:.1f} KB)")

    # Store exact copy in landing zone before any processing
    landing_copy = _make_landing_copy(filepath, landing_path)

    # Read all columns as strings to avoid pandas type inference issues
    df = pd.read_csv(filepath, dtype=_DTYPE_MAP, keep_default_na=False)

    # Add pipeline metadata columns
    df["_source_file"]   = filepath.name
    df["_extracted_at"]  = datetime.now().isoformat()
    df["_sale_date"]     = sale_date
    df["_source_type"]   = "csv"

    logger.info(
        f"✅ Extracted {len(df):,} rows × {len(df.columns)} columns from {filepath.name}"
    )
    return df


def extract_date_range(
    start_date: str,
    end_date: str,
    raw_dir: str = None,
) -> pd.DataFrame:
    """
    Extract and concatenate CSVs for a date range.
    Skips missing files with a warning.
    """
    from datetime import timedelta

    start = datetime.strptime(start_date, "%Y-%m-%d").date()
    end   = datetime.strptime(end_date,   "%Y-%m-%d").date()

    frames = []
    current = start
    while current <= end:
        date_str = current.strftime("%Y-%m-%d")
        try:
            df = extract_csv(date_str, raw_dir=raw_dir)
            frames.append(df)
        except FileNotFoundError as e:
            logger.warning(str(e))
        current += timedelta(days=1)

    if not frames:
        raise ValueError(f"No CSV files found between {start_date} and {end_date}")

    combined = pd.concat(frames, ignore_index=True)
    logger.info(f"📦 Combined {len(frames)} files → {len(combined):,} total rows")
    return combined


# ── CLI ───────────────────────────────────────────────────────────────────────
if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument("--date", default=date.today().strftime("%Y-%m-%d"))
    args = parser.parse_args()

    result = extract_csv(args.date)
    print(result.head(10).to_string())
    print(f"\nShape: {result.shape}")
