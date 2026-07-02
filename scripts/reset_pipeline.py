"""
scripts/reset_pipeline.py
=========================
Hard reset utility for the ETL pipeline.
Clears generated data files and optionally truncates DB tables.

Usage:
    python scripts/reset_pipeline.py --files      # Clear raw, processed, error files
    python scripts/reset_pipeline.py --db         # Truncate all tables
    python scripts/reset_pipeline.py --all        # Do both
"""

import sys
import argparse
from pathlib import Path
import shutil
from sqlalchemy import text

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from load.load_postgres import _get_engine
from utils.logger import get_logger

logger = get_logger("scripts.reset")

def clear_files():
    logger.info("🧹 Clearing data files...")
    dirs_to_clear = [
        ROOT / "data" / "raw",
        ROOT / "data" / "processed",
        ROOT / "data" / "errors",
        ROOT / "data" / "tmp_xcom",
        ROOT / "logs"
    ]
    
    for d in dirs_to_clear:
        if d.exists():
            for item in d.iterdir():
                if item.is_file() and not item.name.startswith("."):
                    item.unlink()
                elif item.is_dir():
                    shutil.rmtree(item)
            logger.info(f"  - Cleared: {d.relative_to(ROOT)}")

def clear_db():
    logger.info("🧨 Truncating database tables...")
    engine = _get_engine()
    
    # Tables in order of dependencies (foreign keys first)
    tables = ["fact_sales", "dim_customers", "dim_products", "dim_stores", "etl_run_log"]
    # We do NOT truncate dim_date because it's static and pre-populated
    
    try:
        with engine.begin() as conn:
            for table in tables:
                conn.execute(text(f"TRUNCATE TABLE sales.{table} CASCADE;"))
                logger.info(f"  - Truncated: sales.{table}")
        logger.info("✅ Database tables truncated.")
    except Exception as e:
        logger.error(f"❌ Failed to truncate DB: {e}")

def main():
    parser = argparse.ArgumentParser(description="Pipeline Reset Utility")
    parser.add_argument("--files", action="store_true", help="Clear generated data files")
    parser.add_argument("--db", action="store_true", help="Truncate database tables")
    parser.add_argument("--all", action="store_true", help="Clear files and database")
    
    args = parser.parse_args()
    
    if not (args.files or args.db or args.all):
        parser.print_help()
        return

    if args.files or args.all:
        clear_files()
        
    if args.db or args.all:
        # Prompt for DB reset to be safe
        response = input("⚠️  WARNING: This will delete ALL data in the database. Continue? (y/N): ")
        if response.lower() == 'y':
            clear_db()
        else:
            logger.info("DB reset aborted.")

if __name__ == "__main__":
    main()
