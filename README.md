# 🛒 Sales Data ETL Pipeline with Apache Airflow

[![Python](https://img.shields.io/badge/Python-3.11-blue)](https://python.org)
[![Airflow](https://img.shields.io/badge/Airflow-2.8.1-red)](https://airflow.apache.org)
[![PostgreSQL](https://img.shields.io/badge/PostgreSQL-15-blue)](https://postgresql.org)
[![Docker](https://img.shields.io/badge/Docker-Compose-2496ED)](https://docker.com)

A production-grade **automated ETL pipeline** that ingests daily retail sales data from CSV files or a REST API, cleans and validates the data, applies business transformations, loads it into a **PostgreSQL star schema**, and schedules everything with **Apache Airflow** — all containerized with **Docker**.

---

## 📐 Architecture

```
          CSV Files / REST API
                   │
                   ▼
         ┌─────────────────┐
         │  Extract Layer  │  extract_csv.py / extract_api.py
         └────────┬────────┘
                  │  Raw DataFrame (Landing Zone copy preserved)
                  ▼
         ┌─────────────────┐
         │ Validate Layer  │  validate_data.py (8 checks)
         └────────┬────────┘
                  │  Valid records only → invalid → data/errors/
                  ▼
         ┌─────────────────┐
         │  Clean Layer    │  clean_sales.py
         └────────┬────────┘
                  │  Normalised, typed, snake_case DataFrame
                  ▼
         ┌─────────────────┐
         │ Business Rules  │  business_rules.py
         └────────┬────────┘
                  │  + revenue, profit, tax, margin, date dims
                  ▼
         ┌─────────────────────────────────┐
         │  PostgreSQL Star Schema         │
         │  fact_sales + 4 dimensions      │
         │  9 Analytical Views             │
         └────────┬────────────────────────┘
                  │
          ┌───────┴───────┐
          │               │
     Airflow DAG     Power BI / Tableau
    (Schedules)      (Connects to views)
```

---

## 🗂️ Project Structure

```
sales-etl-pipeline/
│
├── dags/
│   └── sales_pipeline.py          # Airflow DAG (8 tasks, @daily 6AM)
│
├── extract/
│   ├── extract_csv.py             # CSV extractor with landing zone
│   ├── extract_api.py             # REST API extractor with retry
│   └── mock_api.py                # Flask mock Sales API server
│
├── transform/
│   ├── validate_data.py           # 8 validation checks
│   ├── clean_sales.py             # Normalise, type-convert, deduplicate
│   └── business_rules.py         # Revenue, profit, tax, dimensions
│
├── load/
│   └── load_postgres.py           # Star schema upsert + ETL audit log
│
├── sql/
│   ├── create_tables.sql          # Star schema DDL + dim_date population
│   └── analytical_views.sql      # 9 BI-ready SQL views
│
├── utils/
│   ├── logger.py                  # Rotating file + coloured console logging
│   └── config_loader.py          # YAML config with ${ENV_VAR} resolution
│
├── scripts/
│   └── generate_sample_data.py   # 30-day dirty sales CSV generator
│
├── tests/
│   ├── conftest.py                # Shared pytest fixtures
│   ├── test_validate.py           # 25+ validation tests
│   ├── test_transform.py          # 40+ clean + business logic tests
│   └── test_load.py              # Load layer mock tests
│
├── config/
│   └── config.yaml               # Central configuration
│
├── docker/
│   ├── Dockerfile.airflow         # Custom Airflow image
│   └── Dockerfile.etl            # Standalone ETL runner image
│
├── data/
│   ├── raw/                       # Input CSV files (landing zone)
│   ├── processed/                 # Cleaned output CSVs
│   └── errors/                   # Rejected records with error reasons
│
├── logs/
│   ├── pipeline.log               # All pipeline events (rotating, 10 MB)
│   └── errors.log                # Warnings and errors only
│
├── .env                           # Secrets (DB password, API key, etc.)
├── requirements.txt               # Python dependencies
├── docker-compose.yml             # Full stack: Airflow + PostgreSQL + API
└── README.md
```

---

## ⚡ Quick Start

### Option A — Docker (Recommended, Everything Automated)

```bash
# 1. Clone and enter
git clone <your-repo-url> sales-etl-pipeline
cd sales-etl-pipeline

# 2. Start all services
docker-compose up -d

# 3. Wait ~60 seconds for Airflow to initialise, then open:
#    Airflow UI: http://localhost:8080  (admin / admin)
#    Mock API:   http://localhost:5001/health
#    PostgreSQL: localhost:5432  (etl_user / etl_password_2026)

# 4. Generate sample data inside the ETL container
docker-compose exec airflow-web python scripts/generate_sample_data.py --days 30

# 5. Trigger the DAG manually from the Airflow UI, or wait for 6AM schedule
```

### Option B — Local Python (No Docker)

```bash
# 1. Create virtual environment
python -m venv .venv
.venv\Scripts\activate          # Windows
# source .venv/bin/activate     # Linux/Mac

# 2. Install dependencies
pip install -r requirements.txt

# 3. Set up PostgreSQL locally and update .env
#    POSTGRES_HOST=localhost, etc.

# 4. Generate sample data
python scripts/generate_sample_data.py --days 30

# 5. Run the full pipeline manually for today
python -c "
from extract.extract_csv import extract_csv
from transform.validate_data import validate
from transform.clean_sales import clean
from transform.business_rules import apply_business_rules
from load.load_postgres import load_to_warehouse

df = extract_csv('2026-01-01')
valid_df, stats = validate(df, sale_date='2026-01-01')
clean_df = clean(valid_df, sale_date='2026-01-01')
enriched_df = apply_business_rules(clean_df)
rows = load_to_warehouse(enriched_df, sale_date='2026-01-01', validation_stats=stats)
print(f'Loaded {rows} rows')
"

# 6. Run tests
pytest tests/ -v --tb=short
```

---

## 🔄 Pipeline Steps

| # | Step | File | Description |
|---|------|------|-------------|
| 1 | **Generate Data** | `scripts/generate_sample_data.py` | Creates 30-day CSVs with 500 records/day |
| 2 | **Extract** | `extract/extract_csv.py` | Reads CSV, saves landing copy |
| 2b | **Extract API** | `extract/extract_api.py` | Falls back to REST API with retry |
| 3 | **Validate** | `transform/validate_data.py` | 8 checks; errors → `data/errors/` |
| 4 | **Clean** | `transform/clean_sales.py` | Normalise, type-convert, dedup |
| 5 | **Transform** | `transform/business_rules.py` | Revenue, profit, tax, margins |
| 6 | **Load** | `load/load_postgres.py` | Star schema upsert with audit log |
| 7 | **SQL Views** | `sql/analytical_views.sql` | 9 BI-ready views |
| 8 | **Report** | Power BI / Tableau | Connect to PostgreSQL views |
| 9 | **Schedule** | `dags/sales_pipeline.py` | Airflow DAG, daily at 06:00 AM |

---

## ✅ Validation Rules (Step 3)

| Rule | Check |
|------|-------|
| Required columns | All 9 columns must be present |
| Customer ID | Must not be null or empty |
| Product | Must not be null or empty |
| Quantity | Must be a positive integer > 0 |
| Price | Must be a positive number > 0 |
| Discount | Must be ≥ 0 |
| Order Date | Must match `YYYY-MM-DD` format |
| Payment Mode | Must be one of: UPI, Card, Cash, NetBanking |
| Duplicate Orders | Duplicate Order_ID records are flagged |

---

## 📊 Business Calculations (Step 5)

```
Revenue         = Quantity × Price
Net Revenue     = Revenue − Discount
Tax             = Net Revenue × 0.18     (GST 18%)
Final Amount    = Net Revenue + Tax
Cost            = Price × 0.65 × Quantity  (COGS 65%)
Profit          = Final Amount − Cost
Profit Margin % = (Profit / Final Amount) × 100
```

> **Note**: Tax rate (18%) and COGS rate (65%) are configurable in `config/config.yaml`.

---

## 🗃️ Star Schema

```
                    ┌──────────────┐
                    │  dim_date    │
                    └──────┬───────┘
                           │
┌──────────────┐   ┌───────┴──────────┐   ┌──────────────┐
│ dim_customers │──│   fact_sales     │──│  dim_stores  │
└──────────────┘   └───────┬──────────┘   └──────────────┘
                           │
                    ┌──────┴───────┐
                    │ dim_products │
                    └──────────────┘
```

---

## 📈 Analytical Views

| View | Description |
|------|-------------|
| `vw_daily_revenue` | Revenue, orders, profit per day |
| `vw_top_products` | Products ranked by revenue |
| `vw_sales_by_city` | City revenue with regional breakdown |
| `vw_payment_distribution` | Revenue split by payment method |
| `vw_monthly_trends` | MoM revenue with growth % |
| `vw_top_customers` | Customer lifetime value ranking |
| `vw_profit_analysis` | Profit margins by product |
| `vw_quarterly_summary` | Executive Q1/Q2/Q3/Q4 KPIs |
| `vw_order_size_dist` | Order value bucket distribution |

---

## 📊 Power BI Setup

1. Open **Power BI Desktop**
2. Click **Get Data → PostgreSQL database**
3. Server: `localhost`, Database: `sales_dw`
4. Enter credentials: `etl_user` / `etl_password_2026`
5. Select the views: `vw_daily_revenue`, `vw_top_products`, etc.
6. Build your dashboards!

**Recommended visuals:**
- 📈 Line chart → `vw_monthly_trends` (total_final_amount by month)
- 📊 Bar chart → `vw_top_products` (product_name by gross_revenue)
- 🗺️ Map → `vw_sales_by_city` (city by revenue_share_pct)
- 🍩 Donut → `vw_payment_distribution` (payment_mode)
- 📋 Table → `vw_top_customers` (top 10)

---

## 🌀 Airflow DAG

Access the DAG at **http://localhost:8080** after startup.

```
start
  └─► extract_data           (CSV → API fallback)
        └─► validate_data     (8 quality checks)
              └─► clean_data  (normalise + dedup)
                    └─► apply_business_logic  (metrics)
                          └─► load_to_postgres (star schema)
                                └─► create_analytical_views
                                      └─► generate_pipeline_logs
                                            └─► notify_completion
                                                  └─► end
```

- **Schedule**: Daily at `06:00 AM`
- **Retries**: 2 attempts with 5-minute delay
- **Max Active Runs**: 1 (prevents overlapping runs)
- **XCom**: DataFrames passed between tasks via Parquet files

---

## 🧪 Running Tests

```bash
# All tests
pytest tests/ -v

# With coverage report
pytest tests/ -v --cov=. --cov-report=html

# Individual test files
pytest tests/test_validate.py -v
pytest tests/test_transform.py -v
pytest tests/test_load.py -v
```

---

## 🐳 Docker Services

| Service | Port | Description |
|---------|------|-------------|
| `postgres` | 5432 | PostgreSQL 15 data warehouse |
| `airflow-web` | 8080 | Airflow webserver UI |
| `airflow-sched` | — | Airflow scheduler |
| `mock-api` | 5001 | Flask sales REST API mock |
| `etl-runner` | — | Manual ETL run container |

```bash
# Start all services
docker-compose up -d

# View logs
docker-compose logs -f airflow-sched

# Stop all services
docker-compose down

# Remove everything including volumes
docker-compose down -v
```

---

## ⚙️ Configuration

Edit `config/config.yaml`:

```yaml
business_rules:
  tax_rate:  0.18      # Change GST rate here
  cogs_rate: 0.65      # Change cost assumption here

airflow:
  schedule_interval: "0 6 * * *"   # Change schedule here

data_generation:
  num_records_per_day: 500          # Records per daily CSV
  error_rate:          0.05         # 5% dirty records injected
```

---

## 📋 Tech Stack

| Layer | Technology |
|-------|-----------|
| Language | Python 3.11 |
| Database | PostgreSQL 15 |
| Orchestration | Apache Airflow 2.8.1 |
| Containerization | Docker + Docker Compose |
| Data Processing | Pandas 2.1 |
| DB Connection | SQLAlchemy 2.0 + psycopg2 |
| Mock API | Flask 3.0 |
| Testing | Pytest 7.4 |
| Configuration | YAML + python-dotenv |
| Logging | Python logging (rotating) |

---

## 📝 License

MIT License — Free to use, modify, and distribute.
