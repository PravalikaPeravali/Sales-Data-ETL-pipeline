"""
run_pipeline.py
===============
Main CLI entry point for the Sales ETL Pipeline.

Runs the complete Extract → Validate → Clean → Transform → Load
pipeline for one or more dates, without needing Airflow.

Usage:
    # Run for today
    python run_pipeline.py

    # Run for a specific date
    python run_pipeline.py --date 2026-01-15

    # Run for a date range
    python run_pipeline.py --start 2026-01-01 --end 2026-01-07

    # Use API instead of CSV
    python run_pipeline.py --date 2026-01-01 --source api

    # Dry run (extract + validate only, no DB load)
    python run_pipeline.py --date 2026-01-01 --dry-run

    # Skip DB load (transform only)
    python run_pipeline.py --date 2026-01-01 --no-load
"""

import sys
import argparse
import time
from datetime import datetime, date, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))

from utils.logger import get_logger
from utils.config_loader import load_config

logger = get_logger("pipeline.main")


# ── ANSI colours for terminal output ─────────────────────────────────────────
GREEN  = "\033[92m"
YELLOW = "\033[93m"
RED    = "\033[91m"
CYAN   = "\033[96m"
BOLD   = "\033[1m"
RESET  = "\033[0m"

def _banner(msg: str) -> None:
    width = 64
    logger.info(f"\n{'═' * width}")
    logger.info(f"  {msg}")
    logger.info(f"{'═' * width}")


def _step(num: int, name: str) -> None:
    logger.info(f"\n{CYAN}{'─' * 60}{RESET}")
    logger.info(f"{CYAN}  Step {num}: {name}{RESET}")
    logger.info(f"{CYAN}{'─' * 60}{RESET}")


# ── Pipeline runner for a single date ────────────────────────────────────────
def run_for_date(
    sale_date: str,
    source: str    = "csv",
    dry_run: bool  = False,
    no_load: bool  = False,
    db_url: str    = None,
) -> dict:
    """
    Run the full ETL pipeline for a single date.

    Parameters
    ----------
    sale_date : "YYYY-MM-DD"
    source    : "csv" or "api"
    dry_run   : If True, skip cleaning, transformation, and loading
    no_load   : If True, skip DB load only
    db_url    : Override database URL

    Returns
    -------
    dict with run statistics
    """
    start_time = time.time()
    stats = {
        "sale_date":       sale_date,
        "source":          source,
        "rows_extracted":  0,
        "rows_valid":      0,
        "rows_invalid":    0,
        "rows_loaded":     0,
        "status":          "FAILED",
        "duration_sec":    0,
        "error":           None,
    }

    _banner(f"Sales ETL Pipeline  |  Date: {sale_date}  |  Source: {source.upper()}")

    try:
        # ── Step 1: EXTRACT ───────────────────────────────────────────────────
        _step(1, "EXTRACT")
        if source == "api":
            from extract.extract_api import extract_api
            raw_df = extract_api(sale_date)
        else:
            from extract.extract_csv import extract_csv
            raw_df = extract_csv(sale_date)

        stats["rows_extracted"] = len(raw_df)
        logger.info(f"  Extracted: {len(raw_df):,} rows")

        if raw_df.empty:
            raise ValueError(f"No data extracted for {sale_date}")

        # ── Step 2: VALIDATE ──────────────────────────────────────────────────
        _step(2, "VALIDATE")
        from transform.validate_data import validate
        valid_df, val_stats = validate(raw_df, sale_date=sale_date)

        stats["rows_valid"]   = val_stats["valid_rows"]
        stats["rows_invalid"] = val_stats["invalid_rows"]

        logger.info(
            f"  Valid: {val_stats['valid_rows']:,}  |  "
            f"Invalid: {val_stats['invalid_rows']:,}  |  "
            f"Pass rate: {val_stats['validation_rate']}%"
        )

        if dry_run:
            logger.info(f"\n{YELLOW}  [DRY RUN] Stopping after validation.{RESET}")
            stats["status"] = "DRY_RUN"
            stats["duration_sec"] = round(time.time() - start_time, 2)
            return stats

        if valid_df.empty:
            raise ValueError("All records failed validation. Nothing to process.")

        # ── Step 3: CLEAN ─────────────────────────────────────────────────────
        _step(3, "CLEAN")
        from transform.clean_sales import clean
        clean_df = clean(valid_df, sale_date=sale_date, save=True)
        logger.info(f"  Cleaned: {len(clean_df):,} rows")

        # ── Step 4: BUSINESS RULES ────────────────────────────────────────────
        _step(4, "BUSINESS TRANSFORMATION")
        from transform.business_rules import apply_business_rules
        enriched_df = apply_business_rules(clean_df)

        total_rev    = enriched_df["revenue"].sum()
        total_profit = enriched_df["profit"].sum()
        avg_margin   = enriched_df["profit_margin_pct"].mean()
        logger.info(
            f"  Revenue: ₹{total_rev:>12,.2f}  |  "
            f"Profit: ₹{total_profit:>12,.2f}  |  "
            f"Avg Margin: {avg_margin:.1f}%"
        )

        if no_load:
            logger.info(f"\n{YELLOW}  [NO-LOAD] Skipping database load.{RESET}")
            stats["status"] = "NO_LOAD"
            stats["duration_sec"] = round(time.time() - start_time, 2)
            return stats

        # ── Step 5: LOAD ──────────────────────────────────────────────────────
        _step(5, "LOAD → POSTGRESQL")
        from load.load_postgres import load_to_warehouse
        rows_loaded = load_to_warehouse(
            enriched_df,
            sale_date=sale_date,
            db_url=db_url,
            validation_stats=val_stats,
        )

        stats["rows_loaded"] = rows_loaded
        logger.info(f"  Loaded: {rows_loaded:,} rows into PostgreSQL")

        # ── SUMMARY ───────────────────────────────────────────────────────────
        duration = round(time.time() - start_time, 2)
        stats["status"]       = "SUCCESS"
        stats["duration_sec"] = duration

        _banner(f"Pipeline COMPLETE  |  {rows_loaded:,} rows loaded  |  {duration}s")

    except FileNotFoundError as e:
        stats["error"]        = str(e)
        stats["status"]       = "NO_FILE"
        stats["duration_sec"] = round(time.time() - start_time, 2)
        logger.warning(f"  {RED}No input file found: {e}{RESET}")

    except Exception as e:
        stats["error"]        = str(e)
        stats["status"]       = "FAILED"
        stats["duration_sec"] = round(time.time() - start_time, 2)
        logger.error(f"  {RED}Pipeline failed: {e}{RESET}", exc_info=True)
        raise

    return stats


# ── Date-range runner ────────────────────────────────────────────────────────
def run_date_range(
    start_date: str,
    end_date: str,
    source: str   = "csv",
    dry_run: bool = False,
    no_load: bool = False,
    db_url: str   = None,
) -> list:
    """Run the pipeline for every date in [start_date, end_date]."""
    start = datetime.strptime(start_date, "%Y-%m-%d").date()
    end   = datetime.strptime(end_date,   "%Y-%m-%d").date()

    logger.info(
        f"\n{'═'*64}\n"
        f"  BATCH RUN: {start_date} → {end_date}  "
        f"({(end - start).days + 1} days)\n"
        f"{'═'*64}"
    )

    all_stats  = []
    success    = 0
    failed     = 0
    no_file    = 0

    current = start
    while current <= end:
        date_str = current.strftime("%Y-%m-%d")
        try:
            result = run_for_date(
                date_str,
                source=source,
                dry_run=dry_run,
                no_load=no_load,
                db_url=db_url,
            )
            all_stats.append(result)
            if result["status"] == "SUCCESS":
                success += 1
            elif result["status"] == "NO_FILE":
                no_file += 1
        except Exception:
            failed += 1
            all_stats.append({
                "sale_date": date_str,
                "status":    "FAILED",
                "error":     "See logs",
            })

        current += timedelta(days=1)

    # ── Batch summary ─────────────────────────────────────────────────────────
    total     = len(all_stats)
    total_rows = sum(s.get("rows_loaded", 0) for s in all_stats)

    logger.info(
        f"\n{'═'*64}\n"
        f"  BATCH COMPLETE\n"
        f"  Dates processed : {total}\n"
        f"  Successful      : {success}\n"
        f"  No file found   : {no_file}\n"
        f"  Failed          : {failed}\n"
        f"  Total rows loaded: {total_rows:,}\n"
        f"{'═'*64}"
    )

    return all_stats


# ── CLI entry point ───────────────────────────────────────────────────────────
def main():
    parser = argparse.ArgumentParser(
        description="Sales ETL Pipeline — Manual Runner",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  python run_pipeline.py                              # Run for today
  python run_pipeline.py --date 2026-01-15           # Specific date
  python run_pipeline.py --start 2026-01-01 --end 2026-01-07  # Date range
  python run_pipeline.py --date 2026-01-01 --source api       # Use API
  python run_pipeline.py --date 2026-01-01 --dry-run          # Validate only
  python run_pipeline.py --date 2026-01-01 --no-load          # No DB write
        """,
    )

    # Mutually exclusive date options
    date_group = parser.add_mutually_exclusive_group()
    date_group.add_argument(
        "--date", type=str, default=None,
        help="Single date to process (YYYY-MM-DD). Default: today"
    )
    date_group.add_argument(
        "--start", type=str, default=None,
        help="Start date for range (YYYY-MM-DD). Requires --end"
    )

    parser.add_argument("--end",    type=str, default=None,
                        help="End date for range (YYYY-MM-DD)")
    parser.add_argument("--source", type=str, default="csv",
                        choices=["csv", "api"],
                        help="Data source: 'csv' (default) or 'api'")
    parser.add_argument("--dry-run", action="store_true",
                        help="Extract and validate only. Skip transform and load.")
    parser.add_argument("--no-load", action="store_true",
                        help="Extract, validate, transform but skip DB load.")
    parser.add_argument("--db-url", type=str, default=None,
                        help="Override database URL (SQLAlchemy format)")

    args = parser.parse_args()

    # Validate date args
    if args.start and not args.end:
        parser.error("--start requires --end")
    if args.end and not args.start:
        parser.error("--end requires --start")

    # Run
    if args.start and args.end:
        run_date_range(
            args.start, args.end,
            source=args.source,
            dry_run=args.dry_run,
            no_load=args.no_load,
            db_url=args.db_url,
        )
    else:
        sale_date = args.date or date.today().strftime("%Y-%m-%d")
        run_for_date(
            sale_date,
            source=args.source,
            dry_run=args.dry_run,
            no_load=args.no_load,
            db_url=args.db_url,
        )


if __name__ == "__main__":
    main()
