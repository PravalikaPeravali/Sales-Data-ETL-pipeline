-- ============================================================
--  sql/create_tables.sql
--  Sales Data Warehouse — Star Schema DDL
--
--  Star Schema:
--    fact_sales (central fact table)
--    dim_customers  (customer dimension)
--    dim_products   (product dimension)
--    dim_stores     (city/store dimension)
--    dim_date       (date dimension)
--    etl_run_log    (pipeline audit table)
-- ============================================================

-- ── Schema ────────────────────────────────────────────────────────────────────
CREATE SCHEMA IF NOT EXISTS sales;
SET search_path TO sales, public;

-- ── Extensions ────────────────────────────────────────────────────────────────
CREATE EXTENSION IF NOT EXISTS "uuid-ossp";

-- ============================================================
--  DIMENSION TABLES
-- ============================================================

-- ── dim_customers ─────────────────────────────────────────────────────────────
CREATE TABLE IF NOT EXISTS dim_customers (
    customer_key    SERIAL          PRIMARY KEY,
    customer_id     VARCHAR(20)     NOT NULL UNIQUE,
    city            VARCHAR(50),
    created_at      TIMESTAMP       DEFAULT CURRENT_TIMESTAMP,
    updated_at      TIMESTAMP       DEFAULT CURRENT_TIMESTAMP
);

COMMENT ON TABLE dim_customers IS 'Customer dimension — one row per unique customer';

-- ── dim_products ─────────────────────────────────────────────────────────────
CREATE TABLE IF NOT EXISTS dim_products (
    product_key     SERIAL          PRIMARY KEY,
    product_name    VARCHAR(100)    NOT NULL UNIQUE,
    category        VARCHAR(50),
    created_at      TIMESTAMP       DEFAULT CURRENT_TIMESTAMP
);

COMMENT ON TABLE dim_products IS 'Product dimension — one row per unique product';

-- ── dim_stores (cities used as store proxies) ─────────────────────────────────
CREATE TABLE IF NOT EXISTS dim_stores (
    store_key       SERIAL          PRIMARY KEY,
    city            VARCHAR(50)     NOT NULL UNIQUE,
    region          VARCHAR(50),
    country         VARCHAR(50)     DEFAULT 'India',
    created_at      TIMESTAMP       DEFAULT CURRENT_TIMESTAMP
);

COMMENT ON TABLE dim_stores IS 'Store/city dimension';

-- ── dim_date ─────────────────────────────────────────────────────────────────
CREATE TABLE IF NOT EXISTS dim_date (
    date_key        INTEGER         PRIMARY KEY,   -- YYYYMMDD integer
    full_date       DATE            NOT NULL UNIQUE,
    day_of_month    SMALLINT        NOT NULL,
    day_of_week     SMALLINT        NOT NULL,      -- 0=Mon, 6=Sun
    day_name        VARCHAR(10)     NOT NULL,
    week_of_year    SMALLINT        NOT NULL,
    month_num       SMALLINT        NOT NULL,
    month_name      VARCHAR(10)     NOT NULL,
    quarter         SMALLINT        NOT NULL,
    year            SMALLINT        NOT NULL,
    is_weekend      BOOLEAN         NOT NULL,
    is_month_start  BOOLEAN         NOT NULL,
    is_month_end    BOOLEAN         NOT NULL
);

COMMENT ON TABLE dim_date IS 'Date dimension populated for a 5-year range';

-- ============================================================
--  FACT TABLE
-- ============================================================

CREATE TABLE IF NOT EXISTS fact_sales (
    sale_id             BIGSERIAL       PRIMARY KEY,
    order_id            VARCHAR(30)     NOT NULL,

    -- Foreign keys to dimensions
    customer_key        INTEGER         REFERENCES dim_customers(customer_key),
    product_key         INTEGER         REFERENCES dim_products(product_key),
    store_key           INTEGER         REFERENCES dim_stores(store_key),
    date_key            INTEGER         REFERENCES dim_date(date_key),

    -- Raw measures
    quantity            INTEGER         NOT NULL CHECK (quantity > 0),
    price               NUMERIC(12,2)   NOT NULL CHECK (price > 0),
    discount            NUMERIC(12,2)   NOT NULL DEFAULT 0 CHECK (discount >= 0),
    payment_mode        VARCHAR(20)     NOT NULL,

    -- Derived financial measures
    revenue             NUMERIC(14,2)   NOT NULL,
    net_revenue         NUMERIC(14,2)   NOT NULL,
    tax                 NUMERIC(14,2)   NOT NULL,
    final_amount        NUMERIC(14,2)   NOT NULL,
    cost                NUMERIC(14,2)   NOT NULL,
    profit              NUMERIC(14,2)   NOT NULL,
    profit_margin_pct   NUMERIC(7,2),

    -- Date parts (denormalized for fast reporting)
    order_date          DATE            NOT NULL,
    order_year          SMALLINT,
    order_month         SMALLINT,
    order_quarter       SMALLINT,
    order_day_of_week   VARCHAR(10),
    order_size_bucket   VARCHAR(20),

    -- Pipeline metadata
    source_file         VARCHAR(200),
    source_type         VARCHAR(10),    -- 'csv' or 'api'
    loaded_at           TIMESTAMP       DEFAULT CURRENT_TIMESTAMP,

    CONSTRAINT uq_order_id UNIQUE (order_id)
);

COMMENT ON TABLE fact_sales IS 'Central fact table — one row per sales order';

-- ── Indexes for common query patterns ─────────────────────────────────────────
CREATE INDEX IF NOT EXISTS idx_fact_sales_date_key    ON fact_sales(date_key);
CREATE INDEX IF NOT EXISTS idx_fact_sales_order_date  ON fact_sales(order_date);
CREATE INDEX IF NOT EXISTS idx_fact_sales_product_key ON fact_sales(product_key);
CREATE INDEX IF NOT EXISTS idx_fact_sales_store_key   ON fact_sales(store_key);
CREATE INDEX IF NOT EXISTS idx_fact_sales_customer    ON fact_sales(customer_key);
CREATE INDEX IF NOT EXISTS idx_fact_sales_payment     ON fact_sales(payment_mode);
CREATE INDEX IF NOT EXISTS idx_fact_sales_year_month  ON fact_sales(order_year, order_month);

-- ============================================================
--  ETL AUDIT TABLE
-- ============================================================

CREATE TABLE IF NOT EXISTS etl_run_log (
    run_id          SERIAL          PRIMARY KEY,
    run_date        DATE            NOT NULL,
    dag_run_id      VARCHAR(200),
    source_type     VARCHAR(10),
    source_file     VARCHAR(200),
    total_extracted INTEGER         DEFAULT 0,
    total_valid     INTEGER         DEFAULT 0,
    total_invalid   INTEGER         DEFAULT 0,
    total_loaded    INTEGER         DEFAULT 0,
    status          VARCHAR(20)     DEFAULT 'RUNNING',   -- RUNNING, SUCCESS, FAILED
    error_message   TEXT,
    started_at      TIMESTAMP       DEFAULT CURRENT_TIMESTAMP,
    completed_at    TIMESTAMP,
    duration_sec    NUMERIC(10,2)
);

COMMENT ON TABLE etl_run_log IS 'ETL pipeline audit trail — one row per DAG run';

-- ============================================================
--  POPULATE dim_date (2025-01-01 to 2028-12-31)
-- ============================================================
INSERT INTO dim_date (
    date_key, full_date, day_of_month, day_of_week, day_name,
    week_of_year, month_num, month_name, quarter, year,
    is_weekend, is_month_start, is_month_end
)
SELECT
    TO_CHAR(d, 'YYYYMMDD')::INTEGER                          AS date_key,
    d                                                         AS full_date,
    EXTRACT(DAY FROM d)::SMALLINT                            AS day_of_month,
    EXTRACT(DOW FROM d)::SMALLINT                            AS day_of_week,
    TO_CHAR(d, 'Day')                                        AS day_name,
    EXTRACT(WEEK FROM d)::SMALLINT                           AS week_of_year,
    EXTRACT(MONTH FROM d)::SMALLINT                          AS month_num,
    TO_CHAR(d, 'Month')                                      AS month_name,
    EXTRACT(QUARTER FROM d)::SMALLINT                        AS quarter,
    EXTRACT(YEAR FROM d)::SMALLINT                           AS year,
    EXTRACT(DOW FROM d) IN (0, 6)                            AS is_weekend,
    EXTRACT(DAY FROM d) = 1                                  AS is_month_start,
    d = DATE_TRUNC('MONTH', d) + INTERVAL '1 month' - INTERVAL '1 day'
                                                             AS is_month_end
FROM
    GENERATE_SERIES('2025-01-01'::DATE, '2028-12-31'::DATE, '1 day'::INTERVAL) AS d
ON CONFLICT (date_key) DO NOTHING;

-- ── Seed store dimension with known cities ────────────────────────────────────
INSERT INTO dim_stores (city, region, country) VALUES
    ('Hyderabad',  'South',  'India'),
    ('Bangalore',  'South',  'India'),
    ('Delhi',      'North',  'India'),
    ('Mumbai',     'West',   'India'),
    ('Chennai',    'South',  'India'),
    ('Kolkata',    'East',   'India'),
    ('Pune',       'West',   'India'),
    ('Ahmedabad',  'West',   'India'),
    ('Jaipur',     'North',  'India'),
    ('Surat',      'West',   'India')
ON CONFLICT (city) DO NOTHING;
