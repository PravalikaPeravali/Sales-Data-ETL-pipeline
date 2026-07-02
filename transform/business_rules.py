"""
transform/business_rules.py
============================
Step 5 — Business Transformation Layer

Adds derived financial metrics to the cleaned sales DataFrame:

  revenue         = quantity × price
  net_revenue     = revenue − discount
  tax             = net_revenue × tax_rate (18% GST)
  final_amount    = net_revenue + tax
  cost            = price × cogs_rate × quantity  (65% COGS assumption)
  profit          = final_amount − cost
  profit_margin   = (profit / final_amount) × 100   [%]

Also adds:
  product_category  — derived from product name
  order_year, order_month, order_quarter, order_day_of_week

Usage:
    from transform.business_rules import apply_business_rules
    enriched_df = apply_business_rules(clean_df)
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

logger = get_logger("transform.business_rules")

# Product → Category mapping
PRODUCT_CATEGORY = {
    "Laptop":        "Electronics",
    "Smartphone":    "Electronics",
    "Tablet":        "Electronics",
    "Headphones":    "Electronics",
    "Smartwatch":    "Electronics",
    "Camera":        "Electronics",
    "Mouse":         "Accessories",
    "Keyboard":      "Accessories",
    "Usb Hub":       "Accessories",
    "Webcam":        "Accessories",
    "Monitor Stand": "Accessories",
    "Monitor":       "Peripherals",
    "Printer":       "Peripherals",
    "External Ssd":  "Peripherals",
    "Power Bank":    "Peripherals",
}


def _add_financial_metrics(df: pd.DataFrame, tax_rate: float, cogs_rate: float) -> pd.DataFrame:
    """Calculate all financial derived columns."""
    df = df.copy()

    df["revenue"]      = (df["quantity"] * df["price"]).round(2)
    df["net_revenue"]  = (df["revenue"]  - df["discount"]).round(2)
    # Protect against negative net_revenue (discount > price)
    df["net_revenue"]  = df["net_revenue"].clip(lower=0)

    df["tax"]          = (df["net_revenue"] * tax_rate).round(2)
    df["final_amount"] = (df["net_revenue"] + df["tax"]).round(2)
    df["cost"]         = (df["price"] * cogs_rate * df["quantity"]).round(2)
    df["profit"]       = (df["final_amount"] - df["cost"]).round(2)

    df["profit_margin_pct"] = np.where(
        df["final_amount"] > 0,
        (df["profit"] / df["final_amount"] * 100).round(2),
        0.0,
    )

    return df


def _add_date_dimensions(df: pd.DataFrame) -> pd.DataFrame:
    """Extract date parts from order_date."""
    df = df.copy()

    # Ensure datetime for extraction
    order_dt = pd.to_datetime(df["order_date"], errors="coerce")

    df["order_year"]         = order_dt.dt.year.astype("Int32")
    df["order_month"]        = order_dt.dt.month.astype("Int32")
    df["order_quarter"]      = order_dt.dt.quarter.astype("Int32")
    df["order_day"]          = order_dt.dt.day.astype("Int32")
    df["order_day_of_week"]  = order_dt.dt.day_name()   # "Monday", "Tuesday"…
    df["order_week_of_year"] = order_dt.dt.isocalendar().week.astype("Int32")
    df["order_month_name"]   = order_dt.dt.month_name()

    return df


def _add_product_category(df: pd.DataFrame) -> pd.DataFrame:
    """Map product name to category."""
    df = df.copy()
    df["product_category"] = df["product"].map(PRODUCT_CATEGORY).fillna("Other")
    return df


def _add_order_size_bucket(df: pd.DataFrame) -> pd.DataFrame:
    """Classify orders by final_amount into size buckets."""
    df = df.copy()
    bins   = [0, 1000, 5000, 15000, 50000, float("inf")]
    labels = ["Micro", "Small", "Medium", "Large", "Enterprise"]
    df["order_size_bucket"] = pd.cut(
        df["final_amount"], bins=bins, labels=labels, right=True
    ).astype(str)
    return df


def apply_business_rules(df: pd.DataFrame) -> pd.DataFrame:
    """
    Apply all business transformations to the cleaned DataFrame.

    Parameters
    ----------
    df : Clean DataFrame (output of clean())

    Returns
    -------
    pd.DataFrame enriched with all business metrics
    """
    cfg       = load_config()
    rules     = cfg["business_rules"]
    tax_rate  = float(rules["tax_rate"])
    cogs_rate = float(rules["cogs_rate"])

    total = len(df)
    logger.info(f"⚙️  Applying business rules to {total:,} rows "
                f"(tax={tax_rate*100:.0f}%, COGS={cogs_rate*100:.0f}%)")

    df = _add_financial_metrics(df, tax_rate, cogs_rate)
    df = _add_date_dimensions(df)
    df = _add_product_category(df)
    df = _add_order_size_bucket(df)

    # ── Summary statistics ────────────────────────────────────────────────────
    logger.info(
        f"✅ Business rules applied:\n"
        f"   Total Revenue:     ₹{df['revenue'].sum():>15,.2f}\n"
        f"   Total Net Revenue: ₹{df['net_revenue'].sum():>15,.2f}\n"
        f"   Total Tax:         ₹{df['tax'].sum():>15,.2f}\n"
        f"   Total Final Amt:   ₹{df['final_amount'].sum():>15,.2f}\n"
        f"   Total Cost:        ₹{df['cost'].sum():>15,.2f}\n"
        f"   Total Profit:      ₹{df['profit'].sum():>15,.2f}\n"
        f"   Avg Profit Margin: {df['profit_margin_pct'].mean():>14.2f}%"
    )

    return df
