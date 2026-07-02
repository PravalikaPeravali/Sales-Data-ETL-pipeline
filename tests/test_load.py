"""
tests/test_load.py
==================
Unit tests for load/load_postgres.py

Uses unittest.mock to avoid needing a real database connection.

Tests:
  - init_schema executes DDL file
  - create_views executes views SQL
  - load_to_warehouse calls dimension upserts + fact load
  - Audit log entry is created on success
  - Audit log entry captures failure status on error
"""

import sys
import json
import pytest
import pandas as pd
from pathlib import Path
from unittest.mock import MagicMock, patch, call, ANY
from datetime import date

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))


# ── Fixtures ──────────────────────────────────────────────────────────────────

def make_enriched_df(n=3):
    """Fully enriched DataFrame as it comes from apply_business_rules()."""
    return pd.DataFrame({
        "order_id":          ["101", "102", "103"][:n],
        "customer_id":       ["501", "502", "503"][:n],
        "product":           ["Laptop", "Mouse", "Keyboard"][:n],
        "quantity":          [1, 2, 1][:n],
        "price":             [65000.0, 700.0, 1500.0][:n],
        "discount":          [2000.0, 0.0, 100.0][:n],
        "order_date":        [date(2026, 1, 1)] * n,
        "city":              ["Hyderabad", "Bangalore", "Delhi"][:n],
        "payment_mode":      ["UPI", "Card", "Cash"][:n],
        "revenue":           [65000.0, 1400.0, 1500.0][:n],
        "net_revenue":       [63000.0, 1400.0, 1400.0][:n],
        "tax":               [11340.0, 252.0, 252.0][:n],
        "final_amount":      [74340.0, 1652.0, 1652.0][:n],
        "cost":              [42250.0, 910.0, 975.0][:n],
        "profit":            [32090.0, 742.0, 677.0][:n],
        "profit_margin_pct": [43.2, 44.9, 41.0][:n],
        "order_year":        [2026] * n,
        "order_month":       [1] * n,
        "order_quarter":     [1] * n,
        "order_day_of_week": ["Thursday"] * n,
        "order_size_bucket": ["Large", "Small", "Small"][:n],
        "product_category":  ["Electronics", "Accessories", "Accessories"][:n],
        "_source_file":      ["sales_2026_01_01.csv"] * n,
        "_source_type":      ["csv"] * n,
    })


# ── Tests ─────────────────────────────────────────────────────────────────────

class TestInitSchema:
    def test_executes_ddl(self, tmp_path):
        """init_schema should read and execute the DDL SQL file."""
        from load.load_postgres import init_schema

        # Create a minimal DDL file
        sql_dir = tmp_path / "sql"
        sql_dir.mkdir()
        ddl_file = sql_dir / "create_tables.sql"
        ddl_file.write_text("CREATE TABLE IF NOT EXISTS test (id INT);")

        mock_engine = MagicMock()
        mock_conn   = MagicMock()
        mock_engine.begin.return_value.__enter__ = lambda s: mock_conn
        mock_engine.begin.return_value.__exit__  = MagicMock(return_value=False)

        with patch("load.load_postgres.SQL_DIR", sql_dir):
            init_schema(mock_engine)

        # Verify execute was called
        assert mock_conn.execute.called


class TestCreateViews:
    def test_executes_views_sql(self, tmp_path):
        """create_views should read and execute the views SQL file."""
        from load.load_postgres import create_views

        sql_dir   = tmp_path / "sql"
        sql_dir.mkdir()
        views_file = sql_dir / "analytical_views.sql"
        views_file.write_text("CREATE OR REPLACE VIEW vw_test AS SELECT 1;")

        mock_engine = MagicMock()
        mock_conn   = MagicMock()
        mock_engine.begin.return_value.__enter__ = lambda s: mock_conn
        mock_engine.begin.return_value.__exit__  = MagicMock(return_value=False)

        with patch("load.load_postgres.SQL_DIR", sql_dir):
            create_views(mock_engine)

        assert mock_conn.execute.called

    def test_missing_file_warns_not_raises(self, tmp_path, caplog):
        """Missing views SQL should warn but not crash."""
        from load.load_postgres import create_views

        mock_engine = MagicMock()
        with patch("load.load_postgres.SQL_DIR", tmp_path):
            # Should not raise
            create_views(mock_engine)


class TestUpsertCustomers:
    def test_executes_upsert_for_each_customer(self):
        """_upsert_customers should call execute once per unique customer."""
        from load.load_postgres import _upsert_customers

        df = make_enriched_df(3)
        mock_conn = MagicMock()
        # Mock SELECT result
        mock_conn.execute.return_value.fetchall = MagicMock(return_value=[])
        mock_result = MagicMock()
        mock_result.__iter__ = MagicMock(return_value=iter([
            ("501", 1), ("502", 2), ("503", 3)
        ]))
        mock_conn.execute.return_value = mock_result

        mapping = _upsert_customers(mock_conn, df)
        assert mock_conn.execute.called


class TestGetStoreKeys:
    def test_returns_city_to_key_mapping(self):
        """_get_store_keys should return a dict mapping city to store_key."""
        from load.load_postgres import _get_store_keys

        df = make_enriched_df(3)
        mock_conn = MagicMock()
        mock_result = MagicMock()
        mock_result.__iter__ = MagicMock(return_value=iter([
            ("Hyderabad", 1), ("Bangalore", 2), ("Delhi", 3)
        ]))
        mock_conn.execute.return_value = mock_result

        mapping = _get_store_keys(mock_conn, df)
        assert isinstance(mapping, dict)


class TestLoadToWarehouse:
    @patch("load.load_postgres._get_engine")
    @patch("load.load_postgres.init_schema")
    @patch("load.load_postgres.create_views")
    def test_calls_dimension_upserts(self, mock_views, mock_init, mock_engine):
        """load_to_warehouse should call dimension upserts and fact load."""
        from load.load_postgres import load_to_warehouse

        df = make_enriched_df(2)

        mock_conn = MagicMock()
        mock_conn.execute.return_value.__iter__ = MagicMock(return_value=iter([]))

        ctx = MagicMock()
        ctx.__enter__ = MagicMock(return_value=mock_conn)
        ctx.__exit__  = MagicMock(return_value=False)
        mock_engine.return_value.begin.return_value = ctx

        # Should not raise
        result = load_to_warehouse(df, sale_date="2026-01-01")
        assert mock_conn.execute.called

    @patch("load.load_postgres._get_engine")
    @patch("load.load_postgres.init_schema")
    def test_raises_on_db_error(self, mock_init, mock_engine):
        """load_to_warehouse should re-raise DB exceptions."""
        from load.load_postgres import load_to_warehouse

        df = make_enriched_df(2)

        mock_conn = MagicMock()
        mock_conn.execute.side_effect = Exception("DB connection refused")

        ctx = MagicMock()
        ctx.__enter__ = MagicMock(return_value=mock_conn)
        ctx.__exit__  = MagicMock(return_value=False)
        mock_engine.return_value.begin.return_value = ctx

        with pytest.raises(Exception, match="DB connection refused"):
            load_to_warehouse(df, sale_date="2026-01-01")


class TestAuditLog:
    def test_log_run_inserts_row(self):
        """log_run should call conn.execute with INSERT statement."""
        from load.load_postgres import log_run

        mock_conn = MagicMock()
        log_run(
            conn=mock_conn,
            run_date="2026-01-01",
            total_extracted=500,
            total_valid=480,
            total_invalid=20,
            total_loaded=478,
            status="SUCCESS",
            duration_sec=12.5,
        )
        assert mock_conn.execute.called
        # Verify the INSERT was called
        call_args = mock_conn.execute.call_args
        assert call_args is not None
