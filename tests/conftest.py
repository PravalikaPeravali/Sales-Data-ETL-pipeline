"""
tests/conftest.py
=================
Shared pytest fixtures for the Sales ETL Pipeline test suite.
"""

import sys
import pytest
import pandas as pd
from pathlib import Path
from datetime import date

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))


@pytest.fixture
def sample_raw_df():
    """A mix of valid and invalid raw records (string types)."""
    return pd.DataFrame({
        "Order_ID":    ["101", "102", "103", "104", "105"],
        "Customer_ID": ["501", "",    "503", "504", "505"],
        "Product":     ["Laptop", "Mouse", "Keyboard", "", "Monitor"],
        "Quantity":    ["1",  "2",  "-1",  "1",  "0"],
        "Price":       ["65000", "700", "1500", "0", "12000"],
        "Discount":    ["2000", "0", "100", "0", "0"],
        "Order_Date":  ["2026-01-01", "2026-01-01", "2026-01-01", "bad-date", "2026-01-01"],
        "City":        ["Hyderabad", "Bangalore", "Delhi", "Mumbai", "Chennai"],
        "Payment_Mode":["UPI", "Card", "Cash", "UPI", "Bitcoin"],
    })


@pytest.fixture
def sample_valid_df():
    """A fully valid raw DataFrame (string types)."""
    return pd.DataFrame({
        "Order_ID":    ["201", "202", "203"],
        "Customer_ID": ["601", "602", "603"],
        "Product":     ["Laptop", "Mouse", "Tablet"],
        "Quantity":    ["1", "3", "2"],
        "Price":       ["65000", "700", "25000"],
        "Discount":    ["1000", "0", "500"],
        "Order_Date":  ["2026-02-01", "2026-02-01", "2026-02-01"],
        "City":        ["Hyderabad", "Delhi", "Mumbai"],
        "Payment_Mode":["UPI", "Card", "NetBanking"],
    })


@pytest.fixture
def sample_clean_df():
    """A clean, snake_case, properly typed DataFrame."""
    return pd.DataFrame({
        "order_id":    ["301", "302", "303"],
        "customer_id": ["701", "702", "703"],
        "product":     ["Laptop", "Mouse", "Keyboard"],
        "quantity":    [1, 2, 1],
        "price":       [65000.0, 700.0, 1500.0],
        "discount":    [2000.0, 0.0, 100.0],
        "order_date":  [date(2026, 3, 1), date(2026, 3, 1), date(2026, 3, 1)],
        "city":        ["Hyderabad", "Bangalore", "Delhi"],
        "payment_mode":["UPI", "Card", "Cash"],
    })
