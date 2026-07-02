"""
scripts/generate_sample_data.py
================================
Generates realistic daily sales CSV files for the ETL pipeline demo.

Features:
  - 500 records per day (configurable)
  - Multiple products, cities, payment modes
  - Intentionally injects ~5% invalid records for validation testing
  - Injects ~3% duplicate records for deduplication testing
  - Generates 30 days of data by default

Usage:
    python scripts/generate_sample_data.py
    python scripts/generate_sample_data.py --days 7 --records 200
"""

import os
import sys
import csv
import random
import argparse
import logging
from datetime import datetime, date, timedelta
from pathlib import Path

# ── Make root importable ──────────────────────────────────────────────────────
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from utils.logger import get_logger
from utils.config_loader import load_config

logger = get_logger("data_generator")

# ── Product catalogue ─────────────────────────────────────────────────────────
PRODUCTS = {
    "Laptop":        (35000, 150000),
    "Smartphone":    (8000,  80000),
    "Tablet":        (12000, 60000),
    "Headphones":    (500,   15000),
    "Smartwatch":    (2000,  25000),
    "Camera":        (15000, 100000),
    "Mouse":         (300,   3000),
    "Keyboard":      (500,   8000),
    "USB Hub":       (400,   2500),
    "Webcam":        (800,   5000),
    "Monitor Stand": (600,   3000),
    "Monitor":       (8000,  50000),
    "Printer":       (5000,  30000),
    "External SSD":  (2000,  15000),
    "Power Bank":    (800,   5000),
}

CITIES = [
    "Hyderabad", "Bangalore", "Delhi", "Mumbai", "Chennai",
    "Kolkata",   "Pune",      "Ahmedabad", "Jaipur", "Surat",
]

PAYMENT_MODES = ["UPI", "Card", "Cash", "NetBanking"]

# Weights: UPI is most popular in India
PAYMENT_WEIGHTS = [0.40, 0.30, 0.20, 0.10]

COLUMNS = [
    "Order_ID", "Customer_ID", "Product", "Quantity",
    "Price", "Discount", "Order_Date", "City", "Payment_Mode",
]


# ── Generators ────────────────────────────────────────────────────────────────
def _make_valid_record(order_id: int, sale_date: str) -> dict:
    """Generate a single valid sales record."""
    product = random.choice(list(PRODUCTS.keys()))
    price_min, price_max = PRODUCTS[product]
    price    = round(random.uniform(price_min, price_max), 2)
    quantity = random.randint(1, 5)
    discount = round(random.uniform(0, price * 0.15), 2)  # max 15% discount

    return {
        "Order_ID":    order_id,
        "Customer_ID": random.randint(1000, 9999),
        "Product":     product,
        "Quantity":    quantity,
        "Price":       price,
        "Discount":    discount,
        "Order_Date":  sale_date,
        "City":        random.choices(CITIES, weights=[15, 20, 18, 16, 10, 8, 5, 3, 3, 2])[0],
        "Payment_Mode": random.choices(PAYMENT_MODES, weights=PAYMENT_WEIGHTS)[0],
    }


def _inject_errors(record: dict) -> dict:
    """Randomly corrupt a record to test validation."""
    error_type = random.choice([
        "negative_quantity",
        "zero_price",
        "invalid_date",
        "missing_customer",
        "invalid_payment",
        "null_product",
        "negative_discount",
    ])

    corrupted = record.copy()
    if error_type == "negative_quantity":
        corrupted["Quantity"] = random.randint(-10, -1)
    elif error_type == "zero_price":
        corrupted["Price"] = 0
    elif error_type == "invalid_date":
        corrupted["Order_Date"] = random.choice(["32-13-2026", "not-a-date", "", "2026/99/99"])
    elif error_type == "missing_customer":
        corrupted["Customer_ID"] = ""
    elif error_type == "invalid_payment":
        corrupted["Payment_Mode"] = random.choice(["Bitcoin", "Barter", "Gift Card", ""])
    elif error_type == "null_product":
        corrupted["Product"] = ""
    elif error_type == "negative_discount":
        corrupted["Discount"] = -abs(corrupted["Price"] * 0.5)

    return corrupted


def generate_daily_csv(
    sale_date: date,
    output_dir: Path,
    num_records: int = 500,
    error_rate: float = 0.05,
    duplicate_rate: float = 0.03,
    start_order_id: int = 10000,
) -> Path:
    """
    Generate one CSV file for the given sale_date.

    Returns path to the created file.
    """
    date_str  = sale_date.strftime("%Y-%m-%d")
    date_slug = sale_date.strftime("%Y_%m_%d")
    filename  = output_dir / f"sales_{date_slug}.csv"

    records   = []
    order_id  = start_order_id

    for i in range(num_records):
        record = _make_valid_record(order_id, date_str)
        order_id += 1

        # Inject error with probability error_rate
        if random.random() < error_rate:
            record = _inject_errors(record)

        records.append(record)

    # Inject duplicates
    num_duplicates = int(num_records * duplicate_rate)
    for _ in range(num_duplicates):
        dup = random.choice(records[:num_records // 2]).copy()
        records.append(dup)

    # Shuffle so duplicates and errors are spread throughout
    random.shuffle(records)

    # Write CSV
    with open(filename, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=COLUMNS)
        writer.writeheader()
        writer.writerows(records)

    total = len(records)
    err_count = int(num_records * error_rate)
    logger.info(
        f"Generated {filename.name}: {total} records "
        f"({err_count} errors, {num_duplicates} duplicates injected)"
    )
    return filename


def generate_all(
    num_days: int = 30,
    records_per_day: int = 500,
    error_rate: float = 0.05,
    duplicate_rate: float = 0.03,
    start_date_str: str = "2026-01-01",
    output_dir_str: str = None,
) -> list:
    """Generate CSVs for num_days starting from start_date."""
    cfg        = load_config()
    output_dir = Path(output_dir_str or cfg["paths"]["raw_data"])
    output_dir.mkdir(parents=True, exist_ok=True)

    start_date = datetime.strptime(start_date_str, "%Y-%m-%d").date()
    created    = []

    logger.info(
        f"Generating {num_days} days of sales data "
        f"({records_per_day} records/day) starting {start_date_str}"
    )

    for day_offset in range(num_days):
        sale_date  = start_date + timedelta(days=day_offset)
        start_oid  = 10000 + day_offset * (records_per_day + 50)
        filepath   = generate_daily_csv(
            sale_date=sale_date,
            output_dir=output_dir,
            num_records=records_per_day,
            error_rate=error_rate,
            duplicate_rate=duplicate_rate,
            start_order_id=start_oid,
        )
        created.append(filepath)

    logger.info(f"✅ Done. {len(created)} CSV files written to '{output_dir}'")
    return created


# ── CLI Entry Point ───────────────────────────────────────────────────────────
if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Generate sample sales CSV data")
    parser.add_argument("--days",    type=int,   default=30,          help="Number of days to generate")
    parser.add_argument("--records", type=int,   default=500,         help="Records per day")
    parser.add_argument("--errors",  type=float, default=0.05,        help="Error injection rate (0-1)")
    parser.add_argument("--dups",    type=float, default=0.03,        help="Duplicate injection rate (0-1)")
    parser.add_argument("--start",   type=str,   default="2026-01-01",help="Start date YYYY-MM-DD")
    parser.add_argument("--outdir",  type=str,   default=None,        help="Output directory (overrides config)")
    args = parser.parse_args()

    generate_all(
        num_days=args.days,
        records_per_day=args.records,
        error_rate=args.errors,
        duplicate_rate=args.dups,
        start_date_str=args.start,
        output_dir_str=args.outdir,
    )
