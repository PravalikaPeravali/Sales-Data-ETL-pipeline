"""
load/load_postgres.py
=====================
Step 6 — Load Layer

Loads the enriched DataFrame into the PostgreSQL star schema:
  - Upserts dim_customers, dim_products, dim_stores
  - Resolves foreign keys for all dimension tables
  - Inserts new records into fact_sales (skips duplicates via ON CONFLICT)
  - Creates schema + tables if not yet initialised
  - Executes analytical views SQL
  - Updates the etl_run_log with run statistics

Usage:
    from load.load_postgres import load_to_warehouse
    rows_loaded = load_to_warehouse(enriched_df, sale_date="2026-01-01")
"""

import sys
from pathlib import Path
from datetime import datetime, date

import pandas as pd
from sqlalchemy import create_engine, text, exc

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from utils.logger import get_logger
from utils.config_loader import load_config, get_db_url

logger = get_logger("load.postgres")

SQL_DIR = ROOT / "sql"


# ── Engine factory ────────────────────────────────────────────────────────────
def _get_engine(db_url: str = None):
    url = db_url or get_db_url()
    engine = create_engine(
        url,
        pool_size=5,
        max_overflow=10,
        pool_pre_ping=True,
        connect_args={"connect_timeout": 30},
    )
    logger.debug(f"Database engine created for: {url.split('@')[-1]}")
    return engine


# ── Schema initialisation ─────────────────────────────────────────────────────
def init_schema(engine) -> None:
    """Execute create_tables.sql to initialise the warehouse schema."""
    ddl_file = SQL_DIR / "create_tables.sql"
    if not ddl_file.exists():
        raise FileNotFoundError(f"DDL file not found: {ddl_file}")

    ddl = ddl_file.read_text(encoding="utf-8")
    logger.info("🔧 Initialising warehouse schema…")
    with engine.begin() as conn:
        # Execute each statement separately (psycopg2 limitation with multi-statement)
        for stmt in ddl.split(";"):
            stmt = stmt.strip()
            if stmt and not stmt.startswith("--"):
                conn.execute(text(stmt))
    logger.info("✅ Schema initialised")


def create_views(engine) -> None:
    """Execute analytical_views.sql."""
    views_file = SQL_DIR / "analytical_views.sql"
    if not views_file.exists():
        logger.warning("analytical_views.sql not found — skipping views creation")
        return

    sql = views_file.read_text(encoding="utf-8")
    logger.info("📊 Creating / refreshing analytical views…")
    with engine.begin() as conn:
        for stmt in sql.split(";"):
            stmt = stmt.strip()
            if stmt and not stmt.startswith("--"):
                conn.execute(text(stmt))
    logger.info("✅ Analytical views ready")


# ── Dimension upserts ─────────────────────────────────────────────────────────
def _upsert_customers(conn, df: pd.DataFrame) -> dict:
    """Upsert dim_customers; return {customer_id: customer_key}."""
    customers = df[["customer_id", "city"]].drop_duplicates("customer_id")
    rows = 0
    for _, row in customers.iterrows():
        conn.execute(text("""
            INSERT INTO sales.dim_customers (customer_id, city)
            VALUES (:cid, :city)
            ON CONFLICT (customer_id) DO UPDATE SET city = EXCLUDED.city, updated_at = NOW()
        """), {"cid": str(row["customer_id"]), "city": str(row["city"])})
        rows += 1

    result = conn.execute(text(
        "SELECT customer_id, customer_key FROM sales.dim_customers"
    ))
    mapping = {r[0]: r[1] for r in result}
    logger.debug(f"  dim_customers: {rows} upserted, {len(mapping)} total keys")
    return mapping


def _upsert_products(conn, df: pd.DataFrame) -> dict:
    """Upsert dim_products; return {product_name: product_key}."""
    products = df[["product", "product_category"]].drop_duplicates("product")
    for _, row in products.iterrows():
        conn.execute(text("""
            INSERT INTO sales.dim_products (product_name, category)
            VALUES (:name, :cat)
            ON CONFLICT (product_name) DO NOTHING
        """), {"name": str(row["product"]), "cat": str(row["product_category"])})

    result = conn.execute(text(
        "SELECT product_name, product_key FROM sales.dim_products"
    ))
    mapping = {r[0]: r[1] for r in result}
    logger.debug(f"  dim_products: {len(mapping)} total keys")
    return mapping


def _get_store_keys(conn, df: pd.DataFrame) -> dict:
    """Return {city: store_key} for all cities in df."""
    cities = df["city"].unique().tolist()
    # Insert any new cities not yet in dim_stores
    for city in cities:
        conn.execute(text("""
            INSERT INTO sales.dim_stores (city)
            VALUES (:city)
            ON CONFLICT (city) DO NOTHING
        """), {"city": str(city)})

    result = conn.execute(text(
        "SELECT city, store_key FROM sales.dim_stores"
    ))
    mapping = {r[0]: r[1] for r in result}
    logger.debug(f"  dim_stores: {len(mapping)} total keys")
    return mapping


def _get_date_keys(conn, df: pd.DataFrame) -> dict:
    """Return {date_obj: date_key} for all order dates in df."""
    result = conn.execute(text(
        "SELECT full_date, date_key FROM sales.dim_date"
    ))
    return {r[0]: r[1] for r in result}


# ── Fact load ─────────────────────────────────────────────────────────────────
def _load_fact(conn, df: pd.DataFrame, keys: dict) -> int:
    """
    Insert enriched DataFrame rows into fact_sales.
    Returns number of rows actually inserted.
    """
    customer_keys = keys["customers"]
    product_keys  = keys["products"]
    store_keys    = keys["stores"]
    date_keys     = keys["dates"]

    inserted = 0
    skipped  = 0

    for _, row in df.iterrows():
        try:
            customer_key = customer_keys.get(str(row["customer_id"]))
            product_key  = product_keys.get(str(row["product"]))
            store_key    = store_keys.get(str(row["city"]))
            order_date   = row["order_date"]
            date_key     = date_keys.get(order_date)

            if date_key is None and order_date:
                date_key = int(str(order_date).replace("-", ""))

            conn.execute(text("""
                INSERT INTO sales.fact_sales (
                    order_id, customer_key, product_key, store_key, date_key,
                    quantity, price, discount, payment_mode,
                    revenue, net_revenue, tax, final_amount, cost, profit,
                    profit_margin_pct, order_date,
                    order_year, order_month, order_quarter,
                    order_day_of_week, order_size_bucket,
                    source_file, source_type
                ) VALUES (
                    :order_id, :customer_key, :product_key, :store_key, :date_key,
                    :quantity, :price, :discount, :payment_mode,
                    :revenue, :net_revenue, :tax, :final_amount, :cost, :profit,
                    :profit_margin_pct, :order_date,
                    :order_year, :order_month, :order_quarter,
                    :order_day_of_week, :order_size_bucket,
                    :source_file, :source_type
                )
                ON CONFLICT (order_id) DO NOTHING
            """), {
                "order_id":          str(row["order_id"]),
                "customer_key":      customer_key,
                "product_key":       product_key,
                "store_key":         store_key,
                "date_key":          date_key,
                "quantity":          int(row["quantity"]),
                "price":             float(row["price"]),
                "discount":          float(row.get("discount", 0)),
                "payment_mode":      str(row["payment_mode"]),
                "revenue":           float(row.get("revenue", 0)),
                "net_revenue":       float(row.get("net_revenue", 0)),
                "tax":               float(row.get("tax", 0)),
                "final_amount":      float(row.get("final_amount", 0)),
                "cost":              float(row.get("cost", 0)),
                "profit":            float(row.get("profit", 0)),
                "profit_margin_pct": float(row.get("profit_margin_pct", 0)),
                "order_date":        order_date,
                "order_year":        int(row.get("order_year", 0)) if pd.notna(row.get("order_year")) else None,
                "order_month":       int(row.get("order_month", 0)) if pd.notna(row.get("order_month")) else None,
                "order_quarter":     int(row.get("order_quarter", 0)) if pd.notna(row.get("order_quarter")) else None,
                "order_day_of_week": str(row.get("order_day_of_week", "")),
                "order_size_bucket": str(row.get("order_size_bucket", "")),
                "source_file":       str(row.get("_source_file", "")),
                "source_type":       str(row.get("_source_type", "csv")),
            })
            inserted += 1

        except exc.IntegrityError:
            skipped += 1

    logger.info(f"  📥 fact_sales: {inserted} inserted, {skipped} skipped (duplicates)")
    return inserted


# ── ETL run log ───────────────────────────────────────────────────────────────
def log_run(
    conn,
    run_date: str,
    total_extracted: int,
    total_valid: int,
    total_invalid: int,
    total_loaded: int,
    status: str = "SUCCESS",
    error_message: str = None,
    duration_sec: float = None,
    dag_run_id: str = None,
) -> None:
    """Write a row to etl_run_log."""
    conn.execute(text("""
        INSERT INTO sales.etl_run_log (
            run_date, dag_run_id, total_extracted, total_valid,
            total_invalid, total_loaded, status, error_message,
            completed_at, duration_sec
        ) VALUES (
            :run_date, :dag_run_id, :total_extracted, :total_valid,
            :total_invalid, :total_loaded, :status, :error_message,
            NOW(), :duration_sec
        )
    """), {
        "run_date":       run_date,
        "dag_run_id":     dag_run_id,
        "total_extracted": total_extracted,
        "total_valid":    total_valid,
        "total_invalid":  total_invalid,
        "total_loaded":   total_loaded,
        "status":         status,
        "error_message":  error_message,
        "duration_sec":   duration_sec,
    })


# ── Main entry point ──────────────────────────────────────────────────────────
def load_to_warehouse(
    df: pd.DataFrame,
    sale_date: str = None,
    db_url: str    = None,
    dag_run_id: str = None,
    validation_stats: dict = None,
) -> int:
    """
    Load enriched sales DataFrame into the PostgreSQL data warehouse.

    Parameters
    ----------
    df               : Enriched DataFrame (output of apply_business_rules())
    sale_date        : The business date being loaded
    db_url           : Override database URL
    dag_run_id       : Airflow DAG run ID for audit trail
    validation_stats : Stats dict from validate()

    Returns
    -------
    Number of rows successfully loaded
    """
    start_time = datetime.now()
    sale_date  = sale_date or date.today().strftime("%Y-%m-%d")

    logger.info(f"🗄️  Loading {len(df):,} rows into PostgreSQL (date={sale_date})")

    engine = _get_engine(db_url)

    # Ensure schema exists
    try:
        init_schema(engine)
    except Exception as e:
        logger.warning(f"Schema init warning (may already exist): {e}")

    rows_loaded = 0
    with engine.begin() as conn:
        try:
            # 1. Upsert dimensions
            logger.info("⬆️  Upserting dimensions…")
            customer_keys = _upsert_customers(conn, df)
            product_keys  = _upsert_products(conn, df)
            store_keys    = _get_store_keys(conn, df)
            date_keys     = _get_date_keys(conn, df)

            keys = {
                "customers": customer_keys,
                "products":  product_keys,
                "stores":    store_keys,
                "dates":     date_keys,
            }

            # 2. Load fact
            logger.info("📊 Loading fact_sales…")
            rows_loaded = _load_fact(conn, df, keys)

            # 3. Audit log
            duration = (datetime.now() - start_time).total_seconds()
            vs = validation_stats or {}
            log_run(
                conn,
                run_date=sale_date,
                total_extracted=vs.get("total_rows", len(df)),
                total_valid=vs.get("valid_rows", len(df)),
                total_invalid=vs.get("invalid_rows", 0),
                total_loaded=rows_loaded,
                status="SUCCESS",
                duration_sec=round(duration, 2),
                dag_run_id=dag_run_id,
            )

            logger.info(
                f"✅ Load complete: {rows_loaded} rows in "
                f"{duration:.1f}s"
            )

        except Exception as e:
            duration = (datetime.now() - start_time).total_seconds()
            log_run(
                conn,
                run_date=sale_date,
                total_extracted=0,
                total_valid=0,
                total_invalid=0,
                total_loaded=0,
                status="FAILED",
                error_message=str(e),
                duration_sec=round(duration, 2),
                dag_run_id=dag_run_id,
            )
            logger.error(f"❌ Load failed: {e}")
            raise

    # Create/refresh analytical views (outside the transaction)
    try:
        create_views(engine)
    except Exception as e:
        logger.warning(f"Views creation warning: {e}")

    return rows_loaded
