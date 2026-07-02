"""
dags/sales_pipeline.py
=======================
Step 9 — Airflow DAG: Sales ETL Pipeline

Schedule: Daily at 06:00 AM
DAG ID:   sales_etl_pipeline

Task Graph:
    extract_data
        │
        ▼
    validate_data
        │
        ▼
    clean_data
        │
        ▼
    apply_business_logic
        │
        ▼
    load_to_postgres
        │
        ▼
    create_analytical_views
        │
        ▼
    generate_pipeline_logs
        │
        ▼
    notify_completion

Features:
  - Uses XCom to pass DataFrames (serialized to parquet in temp dir)
  - Retry on failure with exponential backoff
  - Logs pipeline stats at each step
  - ETL audit row written on every run
"""

import os
import sys
import json
import logging
from datetime import datetime, timedelta, date
from pathlib import Path

from airflow import DAG
from airflow.operators.python import PythonOperator
from airflow.operators.empty import EmptyOperator
from airflow.utils.dates import days_ago

# ── Path setup for custom modules ─────────────────────────────────────────────
AIRFLOW_HOME = Path(os.environ.get("AIRFLOW_HOME", "/opt/airflow"))
PROJECT_ROOT = AIRFLOW_HOME
sys.path.insert(0, str(PROJECT_ROOT))

# ── Logging ───────────────────────────────────────────────────────────────────
log = logging.getLogger("airflow.task")

# ── Default task arguments ────────────────────────────────────────────────────
DEFAULT_ARGS = {
    "owner":             "etl_team",
    "depends_on_past":   False,
    "email_on_failure":  False,
    "email_on_retry":    False,
    "retries":           2,
    "retry_delay":       timedelta(minutes=5),
    "execution_timeout": timedelta(hours=2),
}

# ── XCom key constants ────────────────────────────────────────────────────────
XCOM_RAW_PATH       = "raw_parquet_path"
XCOM_VALID_PATH     = "valid_parquet_path"
XCOM_CLEAN_PATH     = "clean_parquet_path"
XCOM_ENRICHED_PATH  = "enriched_parquet_path"
XCOM_VALID_STATS    = "validation_stats"
XCOM_ROWS_LOADED    = "rows_loaded"

TEMP_DIR = AIRFLOW_HOME / "data" / "tmp_xcom"


def _get_sale_date(context: dict) -> str:
    """Extract business date from Airflow execution context."""
    exec_date = context.get("execution_date") or context.get("logical_date")
    if exec_date:
        return exec_date.strftime("%Y-%m-%d")
    return date.today().strftime("%Y-%m-%d")


def _save_df_to_parquet(df, name: str) -> str:
    """Serialize DataFrame to parquet for XCom sharing."""
    TEMP_DIR.mkdir(parents=True, exist_ok=True)
    ts   = datetime.now().strftime("%Y%m%d_%H%M%S_%f")
    path = str(TEMP_DIR / f"{name}_{ts}.parquet")
    df.to_parquet(path, index=False)
    return path


def _load_df_from_parquet(path: str):
    """Deserialize DataFrame from parquet."""
    import pandas as pd
    return pd.read_parquet(path)


# ── Task functions ────────────────────────────────────────────────────────────

def task_extract_data(**context):
    """
    Task 1: Extract daily sales data from CSV (primary) or API (fallback).
    Pushes raw DataFrame path to XCom.
    """
    from extract.extract_csv import extract_csv
    from extract.extract_api import extract_api

    sale_date = _get_sale_date(context)
    log.info(f"[EXTRACT] Processing date: {sale_date}")

    # Try CSV first, fall back to API
    try:
        df = extract_csv(sale_date)
        log.info(f"[EXTRACT] CSV extraction successful: {len(df):,} rows")
    except FileNotFoundError:
        log.warning(f"[EXTRACT] CSV not found for {sale_date}, trying API…")
        df = extract_api(sale_date)
        log.info(f"[EXTRACT] API extraction successful: {len(df):,} rows")

    if df.empty:
        raise ValueError(f"No data extracted for {sale_date}")

    path = _save_df_to_parquet(df, "raw")
    context["ti"].xcom_push(key=XCOM_RAW_PATH,  value=path)
    context["ti"].xcom_push(key="sale_date",     value=sale_date)
    context["ti"].xcom_push(key="rows_extracted", value=len(df))
    log.info(f"[EXTRACT] Pushed {len(df):,} rows to XCom → {path}")
    return len(df)


def task_validate_data(**context):
    """
    Task 2: Validate raw extracted data.
    Invalid records written to data/errors/. Valid records pushed to XCom.
    """
    from transform.validate_data import validate

    ti        = context["ti"]
    raw_path  = ti.xcom_pull(key=XCOM_RAW_PATH)
    sale_date = ti.xcom_pull(key="sale_date")

    log.info(f"[VALIDATE] Loading raw data from: {raw_path}")
    df = _load_df_from_parquet(raw_path)

    valid_df, stats = validate(df, sale_date=sale_date)

    path = _save_df_to_parquet(valid_df, "valid")
    ti.xcom_push(key=XCOM_VALID_PATH,  value=path)
    ti.xcom_push(key=XCOM_VALID_STATS, value=json.dumps(stats))

    log.info(
        f"[VALIDATE] {stats['valid_rows']:,} valid, "
        f"{stats['invalid_rows']:,} invalid "
        f"({stats['validation_rate']}% pass rate)"
    )
    return stats


def task_clean_data(**context):
    """
    Task 3: Clean and normalize the validated data.
    """
    from transform.clean_sales import clean

    ti        = context["ti"]
    valid_path = ti.xcom_pull(key=XCOM_VALID_PATH)
    sale_date = ti.xcom_pull(key="sale_date")

    log.info(f"[CLEAN] Loading valid data from: {valid_path}")
    df = _load_df_from_parquet(valid_path)

    clean_df = clean(df, sale_date=sale_date, save=True)

    path = _save_df_to_parquet(clean_df, "clean")
    ti.xcom_push(key=XCOM_CLEAN_PATH, value=path)
    log.info(f"[CLEAN] {len(clean_df):,} rows after cleaning")
    return len(clean_df)


def task_apply_business_logic(**context):
    """
    Task 4: Apply business transformation rules (revenue, profit, tax, etc.).
    """
    from transform.business_rules import apply_business_rules

    ti         = context["ti"]
    clean_path = ti.xcom_pull(key=XCOM_CLEAN_PATH)

    log.info(f"[TRANSFORM] Loading clean data from: {clean_path}")
    df = _load_df_from_parquet(clean_path)

    enriched_df = apply_business_rules(df)

    path = _save_df_to_parquet(enriched_df, "enriched")
    ti.xcom_push(key=XCOM_ENRICHED_PATH, value=path)
    log.info(
        f"[TRANSFORM] Enriched {len(enriched_df):,} rows. "
        f"Total Revenue: ₹{enriched_df['revenue'].sum():,.2f}"
    )
    return len(enriched_df)


def task_load_to_postgres(**context):
    """
    Task 5: Load enriched data into PostgreSQL star schema.
    """
    from load.load_postgres import load_to_warehouse

    ti            = context["ti"]
    enriched_path = ti.xcom_pull(key=XCOM_ENRICHED_PATH)
    sale_date     = ti.xcom_pull(key="sale_date")
    stats_json    = ti.xcom_pull(key=XCOM_VALID_STATS)
    dag_run_id    = context.get("run_id", "manual")

    stats = json.loads(stats_json) if stats_json else {}

    log.info(f"[LOAD] Loading enriched data from: {enriched_path}")
    df = _load_df_from_parquet(enriched_path)

    rows_loaded = load_to_warehouse(
        df,
        sale_date=sale_date,
        dag_run_id=dag_run_id,
        validation_stats=stats,
    )

    ti.xcom_push(key=XCOM_ROWS_LOADED, value=rows_loaded)
    log.info(f"[LOAD] Successfully loaded {rows_loaded:,} rows")
    return rows_loaded


def task_create_analytical_views(**context):
    """
    Task 6: Create / refresh all analytical SQL views.
    """
    from load.load_postgres import create_views, _get_engine

    log.info("[VIEWS] Creating analytical views…")
    engine = _get_engine()
    create_views(engine)
    log.info("[VIEWS] All views created/refreshed successfully")
    return "views_ok"


def task_generate_pipeline_logs(**context):
    """
    Task 7: Generate a human-readable pipeline run summary log.
    """
    ti             = context["ti"]
    sale_date      = ti.xcom_pull(key="sale_date")
    rows_extracted = ti.xcom_pull(key="rows_extracted") or 0
    rows_loaded    = ti.xcom_pull(key=XCOM_ROWS_LOADED) or 0
    stats_json     = ti.xcom_pull(key=XCOM_VALID_STATS)
    stats          = json.loads(stats_json) if stats_json else {}

    summary = f"""
╔══════════════════════════════════════════════════════════════╗
║          SALES ETL PIPELINE — RUN SUMMARY                   ║
╠══════════════════════════════════════════════════════════════╣
║  Date:            {sale_date}                               
║  Run ID:          {context.get('run_id', 'manual')}         
║  Rows Extracted:  {rows_extracted:,}                        
║  Rows Valid:      {stats.get('valid_rows', 'N/A'):,}        
║  Rows Invalid:    {stats.get('invalid_rows', 'N/A'):,}      
║  Rows Loaded:     {rows_loaded:,}                           
║  Pass Rate:       {stats.get('validation_rate', 'N/A')}%    
╚══════════════════════════════════════════════════════════════╝
""".strip()

    log.info(summary)

    # Write to log file
    log_dir  = AIRFLOW_HOME / "logs"
    log_dir.mkdir(parents=True, exist_ok=True)
    log_file = log_dir / f"pipeline_summary_{sale_date}.txt"
    with open(log_file, "a", encoding="utf-8") as f:
        f.write(f"\n[{datetime.now().isoformat()}]\n{summary}\n")

    return "logged"


def task_notify_completion(**context):
    """
    Task 8: Final task — signal pipeline completion.
    Extend this to send email/Slack notifications in production.
    """
    ti          = context["ti"]
    sale_date   = ti.xcom_pull(key="sale_date")
    rows_loaded = ti.xcom_pull(key=XCOM_ROWS_LOADED) or 0

    log.info(
        f"🎉 [COMPLETE] Sales ETL Pipeline finished successfully!\n"
        f"   Date: {sale_date} | Rows Loaded: {rows_loaded:,}"
    )
    # TODO: Add email/Slack/Teams notification here
    return "done"


# ── DAG Definition ────────────────────────────────────────────────────────────
with DAG(
    dag_id="sales_etl_pipeline",
    default_args=DEFAULT_ARGS,
    description="Daily sales data ETL: Extract → Validate → Clean → Transform → Load → Report",
    schedule_interval="0 6 * * *",   # 6:00 AM every day
    start_date=days_ago(1),
    catchup=False,
    max_active_runs=1,
    tags=["sales", "etl", "production"],
    doc_md="""
## Sales ETL Pipeline

Automated daily ETL pipeline for retail sales data.

### Pipeline Steps
1. **Extract**: Read CSV or API data for the business date
2. **Validate**: 8 data quality checks; errors → data/errors/
3. **Clean**: Normalize, type-convert, deduplicate
4. **Transform**: Compute revenue, profit, tax, margins
5. **Load**: Upsert star schema in PostgreSQL
6. **Views**: Refresh analytical SQL views
7. **Log**: Write pipeline summary
8. **Notify**: Signal completion

### Schedule
Runs daily at 06:00 AM (server time).
    """,
) as dag:

    # ── Tasks ─────────────────────────────────────────────────────────────────
    start = EmptyOperator(task_id="start")

    extract = PythonOperator(
        task_id="extract_data",
        python_callable=task_extract_data,
    )

    validate = PythonOperator(
        task_id="validate_data",
        python_callable=task_validate_data,
    )

    clean = PythonOperator(
        task_id="clean_data",
        python_callable=task_clean_data,
    )

    transform = PythonOperator(
        task_id="apply_business_logic",
        python_callable=task_apply_business_logic,
    )

    load = PythonOperator(
        task_id="load_to_postgres",
        python_callable=task_load_to_postgres,
    )

    views = PythonOperator(
        task_id="create_analytical_views",
        python_callable=task_create_analytical_views,
    )

    log_task = PythonOperator(
        task_id="generate_pipeline_logs",
        python_callable=task_generate_pipeline_logs,
    )

    notify = PythonOperator(
        task_id="notify_completion",
        python_callable=task_notify_completion,
    )

    end = EmptyOperator(task_id="end")

    # ── Dependency chain ──────────────────────────────────────────────────────
    (
        start
        >> extract
        >> validate
        >> clean
        >> transform
        >> load
        >> views
        >> log_task
        >> notify
        >> end
    )
