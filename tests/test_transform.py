"""
tests/test_transform.py
========================
Unit tests for transform/clean_sales.py and transform/business_rules.py

Tests:
  - Whitespace stripping
  - Title-case normalisation
  - Numeric type conversion
  - Date parsing
  - Discount fill
  - Revenue / profit formula accuracy
  - Tax calculation (18% GST)
  - Date dimension extraction
  - Product category mapping
  - Order size bucketing
  - Negative net_revenue clipping
"""

import sys
import math
import pytest
import pandas as pd
import numpy as np
from pathlib import Path
from datetime import date

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from transform.clean_sales    import (
    clean,
    _strip_strings,
    _normalize_text_fields,
    _convert_numeric,
    _convert_dates,
    _fill_missing_discount,
    _drop_full_duplicates,
)
from transform.business_rules import (
    apply_business_rules,
    _add_financial_metrics,
    _add_date_dimensions,
    _add_product_category,
    _add_order_size_bucket,
)

# ── Fixtures ──────────────────────────────────────────────────────────────────

TAX_RATE  = 0.18
COGS_RATE = 0.65


def make_clean_input(n=3):
    """Validated DataFrame ready for cleaning (string types, raw casing)."""
    return pd.DataFrame({
        "Order_ID":    ["101", "102", "103"][:n],
        "Customer_ID": ["501", "502", "503"][:n],
        "Product":     [" laptop ", "MOUSE", "keyboard"][:n],
        "Quantity":    ["1", "2", "3"][:n],
        "Price":       ["65000", "700.50", "1500"][:n],
        "Discount":    ["2000", "0", ""][:n],
        "Order_Date":  ["2026-01-01", "2026-01-02", "2026-01-03"][:n],
        "City":        [" hyderabad", "BANGALORE", "delhi "][:n],
        "Payment_Mode":["upi", "Card", "CASH"][:n],
    })


def make_business_input(n=3):
    """Clean snake_case DataFrame ready for business rules."""
    return pd.DataFrame({
        "order_id":    ["101", "102", "103"][:n],
        "customer_id": ["501", "502", "503"][:n],
        "product":     ["Laptop", "Mouse", "Keyboard"][:n],
        "quantity":    [1, 2, 3][:n],
        "price":       [65000.0, 700.0, 1500.0][:n],
        "discount":    [2000.0, 0.0, 100.0][:n],
        "order_date":  [date(2026, 1, 1), date(2026, 1, 2), date(2026, 1, 3)][:n],
        "city":        ["Hyderabad", "Bangalore", "Delhi"][:n],
        "payment_mode":["UPI", "Card", "Cash"][:n],
    })


# ── Cleaning Tests ────────────────────────────────────────────────────────────

class TestStripStrings:
    def test_strips_leading_trailing(self):
        df = make_clean_input(1)
        df["Product"] = [" laptop "]
        result = _strip_strings(df)
        assert result["Product"][0] == "laptop"

    def test_does_not_strip_middle(self):
        df = make_clean_input(1)
        df["Product"] = ["USB Hub"]
        result = _strip_strings(df)
        assert result["Product"][0] == "USB Hub"


class TestNormalizeTextFields:
    def test_product_title_case(self):
        df = make_clean_input(3)
        result = _normalize_text_fields(df)
        assert result["Product"][0] == "Laptop"
        assert result["Product"][1] == "Mouse"

    def test_city_title_case(self):
        df = make_clean_input(3)
        result = _normalize_text_fields(df)
        assert result["City"][0] == "Hyderabad"
        assert result["City"][1] == "Bangalore"


class TestConvertNumeric:
    def test_quantity_int(self):
        df = make_clean_input(3)
        result = _convert_numeric(df)
        assert result["Quantity"].dtype == int

    def test_price_float(self):
        df = make_clean_input(3)
        result = _convert_numeric(df)
        assert result["Price"][1] == pytest.approx(700.50)

    def test_empty_discount_becomes_zero(self):
        df = make_clean_input(3)
        df.loc[2, "Discount"] = ""
        result = _convert_numeric(df)
        assert result["Discount"][2] == 0.0


class TestConvertDates:
    def test_converts_to_date(self):
        df = make_clean_input(1)
        result = _convert_dates(df)
        assert result["Order_Date"][0] == date(2026, 1, 1)

    def test_invalid_date_becomes_nat(self):
        df = make_clean_input(1)
        df.loc[0, "Order_Date"] = "not-a-date"
        result = _convert_dates(df)
        assert pd.isna(result["Order_Date"][0])


class TestDropFullDuplicates:
    def test_removes_exact_duplicates(self):
        df = make_clean_input(3)
        df_dup = pd.concat([df, df.iloc[[0]]], ignore_index=True)
        result = _drop_full_duplicates(df_dup)
        assert len(result) == 3

    def test_keeps_unique_rows(self):
        df = make_clean_input(3)
        result = _drop_full_duplicates(df)
        assert len(result) == 3


class TestCleanFull:
    def test_column_snake_case(self, tmp_path):
        df = make_clean_input(3)
        result = clean(df, sale_date="2026-01-01",
                       processed_dir=str(tmp_path), save=True)
        assert "order_id" in result.columns
        assert "payment_mode" in result.columns
        assert "Order_ID" not in result.columns

    def test_no_metadata_columns(self, tmp_path):
        df = make_clean_input(3)
        df["_source_file"] = "test.csv"
        result = clean(df, processed_dir=str(tmp_path), save=False)
        meta_cols = [c for c in result.columns if c.startswith("_")]
        assert meta_cols == []

    def test_saves_csv(self, tmp_path):
        df = make_clean_input(3)
        clean(df, sale_date="2026-01-01", processed_dir=str(tmp_path), save=True)
        files = list(tmp_path.glob("clean_*.csv"))
        assert len(files) == 1


# ── Business Rules Tests ──────────────────────────────────────────────────────

class TestFinancialMetrics:
    def test_revenue_formula(self):
        df = make_business_input(1)
        result = _add_financial_metrics(df, TAX_RATE, COGS_RATE)
        expected = 1 * 65000.0
        assert result["revenue"][0] == pytest.approx(expected)

    def test_net_revenue_formula(self):
        df = make_business_input(1)
        result = _add_financial_metrics(df, TAX_RATE, COGS_RATE)
        expected = 65000.0 - 2000.0
        assert result["net_revenue"][0] == pytest.approx(expected)

    def test_tax_formula(self):
        df = make_business_input(1)
        result = _add_financial_metrics(df, TAX_RATE, COGS_RATE)
        expected = (65000.0 - 2000.0) * 0.18
        assert result["tax"][0] == pytest.approx(expected, rel=1e-3)

    def test_final_amount_formula(self):
        df = make_business_input(1)
        result = _add_financial_metrics(df, TAX_RATE, COGS_RATE)
        net  = 65000.0 - 2000.0
        tax  = net * 0.18
        expected = net + tax
        assert result["final_amount"][0] == pytest.approx(expected, rel=1e-3)

    def test_cost_formula(self):
        df = make_business_input(1)
        result = _add_financial_metrics(df, TAX_RATE, COGS_RATE)
        expected = 65000.0 * 0.65 * 1
        assert result["cost"][0] == pytest.approx(expected)

    def test_profit_formula(self):
        df = make_business_input(1)
        result = _add_financial_metrics(df, TAX_RATE, COGS_RATE)
        net   = 65000.0 - 2000.0
        tax   = net * 0.18
        final = net + tax
        cost  = 65000.0 * 0.65 * 1
        expected = final - cost
        assert result["profit"][0] == pytest.approx(expected, rel=1e-3)

    def test_profit_margin_between_0_and_100(self):
        df = make_business_input(3)
        result = _add_financial_metrics(df, TAX_RATE, COGS_RATE)
        assert (result["profit_margin_pct"] >= 0).all()
        assert (result["profit_margin_pct"] <= 100).all()

    def test_negative_net_revenue_clipped(self):
        df = make_business_input(1)
        # Discount > Price
        df.loc[0, "discount"] = 999999.0
        result = _add_financial_metrics(df, TAX_RATE, COGS_RATE)
        assert result["net_revenue"][0] >= 0

    def test_zero_discount_order(self):
        df = make_business_input(1)
        df.loc[0, "discount"] = 0.0
        result = _add_financial_metrics(df, TAX_RATE, COGS_RATE)
        assert result["revenue"][0] == result["net_revenue"][0]

    def test_quantity_2_doubles_revenue(self):
        df = make_business_input(1)
        df2 = make_business_input(1)
        df.loc[0,  "quantity"] = 1
        df2.loc[0, "quantity"] = 2
        df.loc[0,  "discount"] = 0.0
        df2.loc[0, "discount"] = 0.0
        r1 = _add_financial_metrics(df,  TAX_RATE, COGS_RATE)
        r2 = _add_financial_metrics(df2, TAX_RATE, COGS_RATE)
        assert r2["revenue"][0] == pytest.approx(r1["revenue"][0] * 2)


class TestDateDimensions:
    def test_year_extracted(self):
        df = make_business_input(1)
        result = _add_date_dimensions(df)
        assert result["order_year"][0] == 2026

    def test_month_extracted(self):
        df = make_business_input(1)
        result = _add_date_dimensions(df)
        assert result["order_month"][0] == 1

    def test_quarter_extracted(self):
        df = make_business_input(1)
        result = _add_date_dimensions(df)
        assert result["order_quarter"][0] == 1

    def test_day_of_week_is_string(self):
        df = make_business_input(1)
        result = _add_date_dimensions(df)
        assert isinstance(result["order_day_of_week"][0], str)


class TestProductCategory:
    def test_laptop_is_electronics(self):
        df = make_business_input(1)
        df.loc[0, "product"] = "Laptop"
        result = _add_product_category(df)
        assert result["product_category"][0] == "Electronics"

    def test_mouse_is_accessories(self):
        df = make_business_input(1)
        df.loc[0, "product"] = "Mouse"
        result = _add_product_category(df)
        assert result["product_category"][0] == "Accessories"

    def test_unknown_product_is_other(self):
        df = make_business_input(1)
        df.loc[0, "product"] = "Spaceship"
        result = _add_product_category(df)
        assert result["product_category"][0] == "Other"


class TestOrderSizeBucket:
    def test_large_order_bucket(self):
        df = make_business_input(1)
        df["final_amount"] = [30000.0]
        result = _add_order_size_bucket(df)
        assert result["order_size_bucket"][0] == "Large"

    def test_micro_order_bucket(self):
        df = make_business_input(1)
        df["final_amount"] = [500.0]
        result = _add_order_size_bucket(df)
        assert result["order_size_bucket"][0] == "Micro"
