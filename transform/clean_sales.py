"""
transform/clean_sales.py
========================
Step 4 — Data Cleaning Layer

Transforms raw (but validated) string-heavy DataFrame into a clean,
typed, normalized DataFrame ready for business logic:

  - Strip whitespace from all string columns
  - Title-case: Product, City
  - Normalize Payment_Mode casing
  - Convert numeric columns: Quantity (int), Price (float), Discount (float)
  - Convert Order_Date → datetime.date
  - Fill missing Discount → 0.0
  - Drop complete duplicate rows
  - Rename columns to snake_case
  - Remove internal metadata columns before saving
  - Save cleaned data to data/processed/

Usage:
    from transform.clean_sales import clean
    clean_df = clean(valid_df, sale_date="2026-01-01")
"""

import sys
from pathlib import Path
from datetime import datetime

import pandas as pd
import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from utils.logger import get_logger
from utils.config_loader import load_config

logger = get_logger("transform.clean")

# Column rename map: raw → snake_case
COLUMN_RENAME = {
    "Order_ID":    "order_id",
    "Customer_ID": "customer_id",
    "Product":     "product",
    "Quantity":    "quantity",
    "Price":       "price",
    "Discount":    "discount",
    "Order_Date":  "order_date",
    "City":        "city",
    "Payment_Mode":"payment_mode",
}


def _strip_strings(df: pd.DataFrame) -> pd.DataFrame:
    """Strip leading/trailing whitespace from all object columns."""
    str_cols = df.select_dtypes(include="object").columns
    df[str_cols] = df[str_cols].apply(lambda s: s.str.strip())
    return df


def _normalize_text_fields(df: pd.DataFrame) -> pd.DataFrame:
    """Apply proper casing to categorical text fields."""
    # Title case: "laptop" → "Laptop", " LAPTOP " → "Laptop"
    for col in ["Product", "City"]:
        if col in df.columns:
            df[col] = df[col].str.strip().str.title()

    # Title case for payment mode
    if "Payment_Mode" in df.columns:
        df["Payment_Mode"] = df["Payment_Mode"].str.strip().str.title()

    return df


def _convert_numeric(df: pd.DataFrame) -> pd.DataFrame:
    """Convert Quantity, Price, Discount to proper numeric types."""
    df["Quantity"] = pd.to_numeric(df["Quantity"], errors="coerce").fillna(0).astype(int)
    df["Price"]    = pd.to_numeric(df["Price"],    errors="coerce").round(2)
    df["Discount"] = pd.to_numeric(df["Discount"], errors="coerce").fillna(0.0).round(2)
    return df


def _convert_dates(df: pd.DataFrame) -> pd.DataFrame:
    """Convert Order_Date string to datetime.date object."""
    df["Order_Date"] = pd.to_datetime(df["Order_Date"], format="%Y-%m-%d", errors="coerce").dt.date
    return df


def _fill_missing_discount(df: pd.DataFrame) -> pd.DataFrame:
    """Fill any remaining NaN discounts with 0."""
    df["Discount"] = df["Discount"].fillna(0.0)
    return df


def _drop_full_duplicates(df: pd.DataFrame) -> pd.DataFrame:
    """Remove exact duplicate rows (same Order_ID + all fields)."""
    before = len(df)
    df = df.drop_duplicates()
    dropped = before - len(df)
    if dropped:
        logger.info(f"  🗑️  Dropped {dropped} full duplicate rows")
    return df


def _rename_columns(df: pd.DataFrame) -> pd.DataFrame:
    """Rename to snake_case."""
    return df.rename(columns=COLUMN_RENAME)


def _drop_metadata_cols(df: pd.DataFrame) -> pd.DataFrame:
    """Remove pipeline-internal metadata columns."""
    meta_cols = [c for c in df.columns if c.startswith("_")]
    return df.drop(columns=meta_cols, errors="ignore")


def clean(
    df: pd.DataFrame,
    sale_date: str = None,
    processed_dir: str = None,
    save: bool = True,
) -> pd.DataFrame:
    """
    Clean and normalise the validated sales DataFrame.

    Parameters
    ----------
    df            : Validated DataFrame (output of validate())
    sale_date     : Used for naming the output file
    processed_dir : Override for data/processed directory
    save          : Whether to save the cleaned CSV

    Returns
    -------
    pd.DataFrame with clean, typed data in snake_case columns
    """
    cfg   = load_config()
    proc  = Path(processed_dir or cfg["paths"]["processed_data"])
    proc.mkdir(parents=True, exist_ok=True)

    total_in = len(df)
    logger.info(f"🧹 Starting data cleaning on {total_in:,} validated rows…")

    # Step-by-step cleaning pipeline
    df = _strip_strings(df)
    df = _normalize_text_fields(df)
    df = _convert_numeric(df)
    df = _convert_dates(df)
    df = _fill_missing_discount(df)
    df = _drop_full_duplicates(df)

    # Drop pipeline meta columns before saving
    df_clean = _drop_metadata_cols(df)
    df_clean = _rename_columns(df_clean)

    # Reorder columns
    ordered = [
        "order_id", "customer_id", "product", "quantity",
        "price", "discount", "order_date", "city", "payment_mode",
    ]
    extra = [c for c in df_clean.columns if c not in ordered]
    df_clean = df_clean[ordered + extra]

    # Save cleaned file
    if save:
        date_tag = (sale_date or datetime.now().strftime("%Y-%m-%d")).replace("-", "_")
        ts       = datetime.now().strftime("%H%M%S")
        out_file = proc / f"clean_{date_tag}_{ts}.csv"
        df_clean.to_csv(out_file, index=False)
        logger.info(f"💾 Cleaned data saved → {out_file.name}")

    logger.info(
        f"✅ Cleaning complete: {len(df_clean):,} rows remaining "
        f"(removed {total_in - len(df_clean)} rows)"
    )

    # Log dtype summary
    logger.debug(f"Column dtypes:\n{df_clean.dtypes}")

    return df_clean
