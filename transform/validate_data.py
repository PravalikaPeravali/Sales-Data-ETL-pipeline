"""
transform/validate_data.py
==========================
Step 3 — Data Validation Layer

Performs 8 critical validation checks on the extracted DataFrame:
  1. Required columns present
  2. Quantity > 0
  3. Price > 0
  4. Discount >= 0
  5. Order_Date format YYYY-MM-DD
  6. Customer_ID not null/empty
  7. Payment_Mode in allowed list
  8. Duplicate Order_IDs

Invalid records are:
  - Written to data/errors/invalid_YYYY_MM_DD.csv with an error reason column
  - Logged to logs/errors.log
  - Removed from the returned DataFrame (pipeline continues uninterrupted)

Usage:
    from transform.validate_data import validate
    valid_df, stats = validate(raw_df, sale_date="2026-01-01")
"""

import sys
from pathlib import Path
from datetime import datetime

import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from utils.logger import get_logger
from utils.config_loader import load_config

logger = get_logger("transform.validate")

REQUIRED_COLUMNS = [
    "Order_ID", "Customer_ID", "Product", "Quantity",
    "Price", "Discount", "Order_Date", "City", "Payment_Mode",
]


# ── Individual check functions ────────────────────────────────────────────────
def _check_required_columns(df: pd.DataFrame) -> None:
    """Raise ValueError if any required column is missing."""
    missing = [c for c in REQUIRED_COLUMNS if c not in df.columns]
    if missing:
        raise ValueError(f"Missing required columns: {missing}")


def _flag_missing_customer(df: pd.DataFrame) -> pd.Series:
    return df["Customer_ID"].astype(str).str.strip().eq("") | df["Customer_ID"].isna()


def _flag_missing_product(df: pd.DataFrame) -> pd.Series:
    return df["Product"].astype(str).str.strip().eq("") | df["Product"].isna()


def _flag_invalid_quantity(df: pd.DataFrame) -> pd.Series:
    qty = pd.to_numeric(df["Quantity"], errors="coerce")
    return qty.isna() | (qty <= 0)


def _flag_invalid_price(df: pd.DataFrame) -> pd.Series:
    price = pd.to_numeric(df["Price"], errors="coerce")
    return price.isna() | (price <= 0)


def _flag_invalid_discount(df: pd.DataFrame) -> pd.Series:
    disc = pd.to_numeric(df["Discount"], errors="coerce")
    return disc.isna() | (disc < 0)


def _flag_invalid_date(df: pd.DataFrame) -> pd.Series:
    def is_bad_date(val):
        try:
            datetime.strptime(str(val).strip(), "%Y-%m-%d")
            return False
        except (ValueError, TypeError):
            return True
    return df["Order_Date"].apply(is_bad_date)


def _flag_invalid_payment(df: pd.DataFrame, valid_modes: list) -> pd.Series:
    normalized = df["Payment_Mode"].astype(str).str.strip()
    return ~normalized.isin(valid_modes)


def _flag_duplicate_orders(df: pd.DataFrame) -> pd.Series:
    return df.duplicated(subset=["Order_ID"], keep="first")


# ── Main validate function ────────────────────────────────────────────────────
def validate(
    df: pd.DataFrame,
    sale_date: str = None,
    error_dir: str = None,
) -> tuple[pd.DataFrame, dict]:
    """
    Validate sales DataFrame. Returns (valid_df, stats_dict).

    Parameters
    ----------
    df         : Raw extracted DataFrame
    sale_date  : Used for naming the error output file
    error_dir  : Override for data/errors directory

    Returns
    -------
    valid_df   : DataFrame with only valid records
    stats      : Dict with validation statistics
    """
    cfg       = load_config()
    err_path  = Path(error_dir or cfg["paths"]["error_data"])
    err_path.mkdir(parents=True, exist_ok=True)

    valid_modes = cfg["business_rules"]["valid_payment_modes"]
    total_rows  = len(df)

    logger.info(f"🔍 Starting validation on {total_rows:,} rows…")

    # Structural check first
    _check_required_columns(df)

    # ── Build error mask ──────────────────────────────────────────────────────
    error_reasons = pd.Series([""] * len(df), index=df.index)

    checks = {
        "MISSING_CUSTOMER_ID":  _flag_missing_customer(df),
        "MISSING_PRODUCT":      _flag_missing_product(df),
        "INVALID_QUANTITY":     _flag_invalid_quantity(df),
        "INVALID_PRICE":        _flag_invalid_price(df),
        "INVALID_DISCOUNT":     _flag_invalid_discount(df),
        "INVALID_DATE_FORMAT":  _flag_invalid_date(df),
        "INVALID_PAYMENT_MODE": _flag_invalid_payment(df, valid_modes),
        "DUPLICATE_ORDER_ID":   _flag_duplicate_orders(df),
    }

    check_counts = {}
    for reason, mask in checks.items():
        count = mask.sum()
        check_counts[reason] = int(count)
        if count:
            logger.warning(f"  ⚠️  {reason}: {count} records")
        # Append reason string
        error_reasons[mask] = error_reasons[mask].where(
            error_reasons[mask] == "",
            error_reasons[mask] + " | " + reason
        ).where(
            error_reasons[mask] != "",
            reason
        )

    # Combined invalid mask
    invalid_mask = pd.Series(False, index=df.index)
    for mask in checks.values():
        invalid_mask |= mask

    invalid_df = df[invalid_mask].copy()
    valid_df   = df[~invalid_mask].copy()

    invalid_df["_validation_error"] = error_reasons[invalid_mask]

    # ── Write error file ──────────────────────────────────────────────────────
    if not invalid_df.empty:
        date_tag  = (sale_date or datetime.now().strftime("%Y-%m-%d")).replace("-", "_")
        ts        = datetime.now().strftime("%H%M%S")
        err_file  = err_path / f"invalid_{date_tag}_{ts}.csv"
        invalid_df.to_csv(err_file, index=False)
        logger.warning(
            f"📋 {len(invalid_df)} invalid records written → {err_file.name}"
        )

    # ── Statistics ────────────────────────────────────────────────────────────
    stats = {
        "total_rows":       total_rows,
        "valid_rows":       len(valid_df),
        "invalid_rows":     len(invalid_df),
        "validation_rate":  round(len(valid_df) / total_rows * 100, 2) if total_rows else 0,
        "checks":           check_counts,
    }

    logger.info(
        f"✅ Validation complete: {stats['valid_rows']:,} valid, "
        f"{stats['invalid_rows']:,} invalid "
        f"({stats['validation_rate']}% pass rate)"
    )

    return valid_df.reset_index(drop=True), stats
