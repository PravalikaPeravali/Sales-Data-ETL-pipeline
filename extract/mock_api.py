"""
extract/mock_api.py
===================
Lightweight Flask mock server that simulates a Sales REST API.

Endpoints:
    GET  /health           → {"status": "ok"}
    GET  /sales?date=YYYY-MM-DD  → JSON array of sales records
    GET  /sales/schema     → column schema

The mock API serves data directly from the generated CSV files.
Run this server before calling extract_api.py:
    python extract/mock_api.py

Then in another terminal:
    curl "http://localhost:5001/sales?date=2026-01-01"
"""

import sys
import json
import csv
from pathlib import Path
from datetime import date

from flask import Flask, jsonify, request, abort

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from utils.logger import get_logger
from utils.config_loader import load_config

logger = get_logger("mock_api")
cfg    = load_config()

app = Flask(__name__)

API_KEY  = cfg["api"]["api_key"]
RAW_DIR  = Path(cfg["paths"]["raw_data"])

# ── Auth helper ───────────────────────────────────────────────────────────────
def _check_auth():
    key = request.headers.get("X-API-Key") or request.args.get("api_key")
    if key != API_KEY:
        abort(401, "Unauthorized: Invalid or missing API key")


# ── Routes ────────────────────────────────────────────────────────────────────
@app.route("/health")
def health():
    return jsonify({"status": "ok", "service": "Sales Mock API", "version": "1.0"})


@app.route("/sales/schema")
def schema():
    _check_auth()
    return jsonify({
        "columns": [
            {"name": "Order_ID",     "type": "integer"},
            {"name": "Customer_ID",  "type": "integer"},
            {"name": "Product",      "type": "string"},
            {"name": "Quantity",     "type": "integer"},
            {"name": "Price",        "type": "float"},
            {"name": "Discount",     "type": "float"},
            {"name": "Order_Date",   "type": "date"},
            {"name": "City",         "type": "string"},
            {"name": "Payment_Mode", "type": "string"},
        ]
    })


@app.route("/sales")
def get_sales():
    _check_auth()

    sale_date = request.args.get("date", date.today().strftime("%Y-%m-%d"))
    limit     = int(request.args.get("limit", 1000))
    offset    = int(request.args.get("offset", 0))

    date_slug = sale_date.replace("-", "_")
    csv_path  = RAW_DIR / f"sales_{date_slug}.csv"

    if not csv_path.exists():
        return jsonify({
            "error": f"No data found for date {sale_date}",
            "date":  sale_date,
            "count": 0,
            "data":  [],
        }), 404

    records = []
    with open(csv_path, "r", encoding="utf-8") as f:
        reader = csv.DictReader(f)
        for row in reader:
            records.append(row)

    paginated = records[offset: offset + limit]

    logger.info(f"API served {len(paginated)} records for date={sale_date}")

    return jsonify({
        "date":   sale_date,
        "count":  len(paginated),
        "total":  len(records),
        "offset": offset,
        "limit":  limit,
        "data":   paginated,
    })


@app.route("/sales/dates")
def available_dates():
    _check_auth()
    csvs  = sorted(RAW_DIR.glob("sales_*.csv"))
    dates = [f.stem.replace("sales_", "").replace("_", "-") for f in csvs]
    return jsonify({"available_dates": dates, "count": len(dates)})


# ── Entry Point ───────────────────────────────────────────────────────────────
if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument("--host", default="0.0.0.0")
    parser.add_argument("--port", type=int, default=5001)
    parser.add_argument("--debug", action="store_true")
    args = parser.parse_args()

    logger.info(f"🚀 Starting Sales Mock API on http://{args.host}:{args.port}")
    logger.info(f"   API Key: {API_KEY}")
    logger.info(f"   Data dir: {RAW_DIR.resolve()}")
    app.run(host=args.host, port=args.port, debug=args.debug)
