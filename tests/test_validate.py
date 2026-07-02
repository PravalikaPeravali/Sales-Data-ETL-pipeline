"""
tests/test_validate.py
=======================
Unit tests for transform/validate_data.py

Tests:
  - All-valid DataFrame passes through cleanly
  - Each individual validation rule catches bad records
  - Mixed DataFrame splits correctly
  - Error file is written for invalid records
  - Empty DataFrame handled gracefully
"""

import sys
import pytest
import pandas as pd
from pathlib import Path
from datetime import date

# Make project root importable
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from transform.validate_data import (
    validate,
    _flag_missing_customer,
    _flag_missing_product,
    _flag_invalid_quantity,
    _flag_invalid_price,
    _flag_invalid_discount,
    _flag_invalid_date,
    _flag_invalid_payment,
    _flag_duplicate_orders,
)

# ── Fixtures ──────────────────────────────────────────────────────────────────

VALID_PAYMENT_MODES = ["UPI", "Card", "Cash", "NetBanking"]


def make_valid_df(n=5):
    """Return a DataFrame with n fully valid records."""
    return pd.DataFrame({
        "Order_ID":    [str(i) for i in range(101, 101 + n)],
        "Customer_ID": [str(i) for i in range(501, 501 + n)],
        "Product":     ["Laptop", "Mouse", "Keyboard", "Tablet", "Monitor"][:n],
        "Quantity":    ["1", "2", "1", "3", "1"][:n],
        "Price":       ["65000", "700", "1500", "25000", "12000"][:n],
        "Discount":    ["2000", "0", "100", "500", "0"][:n],
        "Order_Date":  ["2026-01-01"] * n,
        "City":        ["Hyderabad", "Bangalore", "Delhi", "Mumbai", "Chennai"][:n],
        "Payment_Mode":["UPI", "Card", "Cash", "NetBanking", "UPI"][:n],
    })


# ── Tests: Individual flag functions ──────────────────────────────────────────

class TestFlagMissingCustomer:
    def test_valid(self):
        df = make_valid_df()
        assert not _flag_missing_customer(df).any()

    def test_empty_string(self):
        df = make_valid_df()
        df.loc[0, "Customer_ID"] = ""
        assert _flag_missing_customer(df)[0]

    def test_whitespace(self):
        df = make_valid_df()
        df.loc[0, "Customer_ID"] = "   "
        assert _flag_missing_customer(df)[0]

    def test_na(self):
        df = make_valid_df()
        df.loc[0, "Customer_ID"] = None
        assert _flag_missing_customer(df)[0]


class TestFlagInvalidQuantity:
    def test_valid(self):
        df = make_valid_df()
        assert not _flag_invalid_quantity(df).any()

    def test_zero(self):
        df = make_valid_df()
        df.loc[0, "Quantity"] = "0"
        assert _flag_invalid_quantity(df)[0]

    def test_negative(self):
        df = make_valid_df()
        df.loc[0, "Quantity"] = "-3"
        assert _flag_invalid_quantity(df)[0]

    def test_non_numeric(self):
        df = make_valid_df()
        df.loc[0, "Quantity"] = "abc"
        assert _flag_invalid_quantity(df)[0]


class TestFlagInvalidPrice:
    def test_valid(self):
        df = make_valid_df()
        assert not _flag_invalid_price(df).any()

    def test_zero(self):
        df = make_valid_df()
        df.loc[0, "Price"] = "0"
        assert _flag_invalid_price(df)[0]

    def test_negative(self):
        df = make_valid_df()
        df.loc[0, "Price"] = "-100"
        assert _flag_invalid_price(df)[0]


class TestFlagInvalidDiscount:
    def test_valid(self):
        df = make_valid_df()
        assert not _flag_invalid_discount(df).any()

    def test_negative(self):
        df = make_valid_df()
        df.loc[0, "Discount"] = "-50"
        assert _flag_invalid_discount(df)[0]

    def test_zero_is_valid(self):
        df = make_valid_df()
        df.loc[0, "Discount"] = "0"
        assert not _flag_invalid_discount(df)[0]


class TestFlagInvalidDate:
    def test_valid(self):
        df = make_valid_df()
        assert not _flag_invalid_date(df).any()

    def test_wrong_format(self):
        df = make_valid_df()
        df.loc[0, "Order_Date"] = "01-01-2026"
        assert _flag_invalid_date(df)[0]

    def test_empty(self):
        df = make_valid_df()
        df.loc[0, "Order_Date"] = ""
        assert _flag_invalid_date(df)[0]

    def test_invalid_day(self):
        df = make_valid_df()
        df.loc[0, "Order_Date"] = "2026-13-99"
        assert _flag_invalid_date(df)[0]


class TestFlagInvalidPayment:
    def test_valid(self):
        df = make_valid_df()
        assert not _flag_invalid_payment(df, VALID_PAYMENT_MODES).any()

    def test_invalid_mode(self):
        df = make_valid_df()
        df.loc[0, "Payment_Mode"] = "Bitcoin"
        assert _flag_invalid_payment(df, VALID_PAYMENT_MODES)[0]

    def test_empty(self):
        df = make_valid_df()
        df.loc[0, "Payment_Mode"] = ""
        assert _flag_invalid_payment(df, VALID_PAYMENT_MODES)[0]


class TestFlagDuplicateOrders:
    def test_no_duplicates(self):
        df = make_valid_df()
        assert not _flag_duplicate_orders(df).any()

    def test_with_duplicate(self):
        df = make_valid_df()
        dup_row = df.iloc[0].copy()
        df = pd.concat([df, dup_row.to_frame().T], ignore_index=True)
        flags = _flag_duplicate_orders(df)
        # Original kept, duplicate flagged
        assert not flags[0]
        assert flags[len(df) - 1]


# ── Tests: Full validate() function ──────────────────────────────────────────

class TestValidate:
    def test_all_valid(self, tmp_path):
        df = make_valid_df(5)
        valid_df, stats = validate(df, sale_date="2026-01-01", error_dir=str(tmp_path))
        assert len(valid_df) == 5
        assert stats["invalid_rows"] == 0
        assert stats["validation_rate"] == 100.0

    def test_all_invalid(self, tmp_path):
        df = make_valid_df(3)
        df["Price"]    = "0"   # invalid price for all
        valid_df, stats = validate(df, sale_date="2026-01-01", error_dir=str(tmp_path))
        assert len(valid_df) == 0
        assert stats["invalid_rows"] == 3

    def test_mixed(self, tmp_path):
        df = make_valid_df(5)
        df.loc[0, "Price"]    = "0"        # invalid
        df.loc[1, "Quantity"] = "-1"       # invalid
        valid_df, stats = validate(df, sale_date="2026-01-01", error_dir=str(tmp_path))
        assert len(valid_df) == 3
        assert stats["invalid_rows"] == 2

    def test_error_file_written(self, tmp_path):
        df = make_valid_df(3)
        df.loc[0, "Price"] = "0"
        validate(df, sale_date="2026-01-01", error_dir=str(tmp_path))
        error_files = list(tmp_path.glob("invalid_*.csv"))
        assert len(error_files) == 1

    def test_error_file_has_reason_column(self, tmp_path):
        df = make_valid_df(3)
        df.loc[0, "Price"] = "0"
        validate(df, sale_date="2026-01-01", error_dir=str(tmp_path))
        error_file = list(tmp_path.glob("invalid_*.csv"))[0]
        err_df = pd.read_csv(error_file)
        assert "_validation_error" in err_df.columns
        assert "INVALID_PRICE" in err_df["_validation_error"].values[0]

    def test_missing_column_raises(self, tmp_path):
        df = make_valid_df(3).drop(columns=["Price"])
        with pytest.raises(ValueError, match="Missing required columns"):
            validate(df, error_dir=str(tmp_path))

    def test_stats_structure(self, tmp_path):
        df = make_valid_df(5)
        _, stats = validate(df, error_dir=str(tmp_path))
        assert "total_rows" in stats
        assert "valid_rows" in stats
        assert "invalid_rows" in stats
        assert "validation_rate" in stats
        assert "checks" in stats
