"""
scripts/check_db.py
===================
Runs a quick health check and summary of the data warehouse.
Outputs total row counts for all tables and key business metrics.

Usage:
    python scripts/check_db.py
"""

import sys
from pathlib import Path
from sqlalchemy import text

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from load.load_postgres import _get_engine
from utils.logger import get_logger

logger = get_logger("scripts.check_db")


def main():
    logger.info("🔍 Checking Data Warehouse Health...")
    
    try:
        engine = _get_engine()
        with engine.connect() as conn:
            # Check schema exists
            schema_exists = conn.execute(text(
                "SELECT schema_name FROM information_schema.schemata WHERE schema_name = 'sales'"
            )).scalar()
            
            if not schema_exists:
                logger.error("❌ Schema 'sales' does not exist. The pipeline has not run successfully yet.")
                return

            # Get row counts for tables
            tables = ["dim_customers", "dim_products", "dim_stores", "dim_date", "fact_sales", "etl_run_log"]
            logger.info("\n📊 Table Row Counts:")
            for table in tables:
                try:
                    count = conn.execute(text(f"SELECT COUNT(*) FROM sales.{table}")).scalar()
                    logger.info(f"  - {table:<15} : {count:,} rows")
                except Exception as e:
                    logger.warning(f"  - {table:<15} : Error reading ({e})")
            
            # Key Metrics
            logger.info("\n💰 Key Business Metrics (from fact_sales):")
            try:
                result = conn.execute(text("""
                    SELECT 
                        COUNT(order_id) as total_orders,
                        COALESCE(SUM(revenue), 0) as total_revenue,
                        COALESCE(SUM(profit), 0) as total_profit,
                        MIN(order_date) as first_order,
                        MAX(order_date) as last_order
                    FROM sales.fact_sales
                """)).fetchone()
                
                if result.total_orders > 0:
                    logger.info(f"  - Total Orders : {result.total_orders:,}")
                    logger.info(f"  - Total Revenue: ₹{result.total_revenue:,.2f}")
                    logger.info(f"  - Total Profit : ₹{result.total_profit:,.2f}")
                    logger.info(f"  - Date Range   : {result.first_order} to {result.last_order}")
                else:
                    logger.info("  - No sales data loaded yet.")
            except Exception as e:
                logger.warning(f"  - Could not query metrics: {e}")

            logger.info("\n✅ DB Check Complete.")
    
    except Exception as e:
        logger.error(f"❌ Database connection failed: {e}")

if __name__ == "__main__":
    main()
