-- ============================================================
--  sql/analytical_views.sql
--  Business Intelligence Views for Power BI / Tableau
--
--  Views:
--    vw_daily_revenue        — Revenue and orders by day
--    vw_top_products         — Top products by revenue
--    vw_sales_by_city        — Revenue breakdown by city
--    vw_payment_distribution — Orders and revenue by payment mode
--    vw_monthly_trends       — Month-over-month revenue
--    vw_top_customers        — Top 10 customers by spend
--    vw_profit_analysis      — Profit margins by product
--    vw_quarterly_summary    — Executive quarterly summary
--    vw_order_size_dist      — Order size bucket distribution
-- ============================================================

SET search_path TO sales, public;

-- ── 1. Daily Revenue ─────────────────────────────────────────────────────────
CREATE OR REPLACE VIEW vw_daily_revenue AS
SELECT
    fs.order_date,
    dd.day_name,
    dd.is_weekend,
    COUNT(DISTINCT fs.order_id)         AS total_orders,
    COUNT(DISTINCT fs.customer_key)     AS unique_customers,
    SUM(fs.quantity)                    AS total_units,
    SUM(fs.revenue)                     AS gross_revenue,
    SUM(fs.discount)                    AS total_discount,
    SUM(fs.net_revenue)                 AS net_revenue,
    SUM(fs.tax)                         AS total_tax,
    SUM(fs.final_amount)                AS total_final_amount,
    SUM(fs.profit)                      AS total_profit,
    ROUND(AVG(fs.profit_margin_pct),2)  AS avg_profit_margin_pct,
    ROUND(AVG(fs.final_amount),2)       AS avg_order_value
FROM fact_sales fs
JOIN dim_date  dd ON fs.date_key = dd.date_key
GROUP BY fs.order_date, dd.day_name, dd.is_weekend
ORDER BY fs.order_date DESC;

COMMENT ON VIEW vw_daily_revenue IS 'Daily sales KPIs — revenue, orders, profit';

-- ── 2. Top Products ───────────────────────────────────────────────────────────
CREATE OR REPLACE VIEW vw_top_products AS
SELECT
    dp.product_name,
    dp.category,
    COUNT(fs.order_id)                  AS total_orders,
    SUM(fs.quantity)                    AS total_units_sold,
    SUM(fs.revenue)                     AS gross_revenue,
    SUM(fs.discount)                    AS total_discount_given,
    SUM(fs.final_amount)                AS total_final_amount,
    SUM(fs.profit)                      AS total_profit,
    ROUND(AVG(fs.profit_margin_pct),2)  AS avg_profit_margin_pct,
    ROUND(AVG(fs.price),2)              AS avg_selling_price,
    RANK() OVER (ORDER BY SUM(fs.revenue) DESC) AS revenue_rank
FROM fact_sales  fs
JOIN dim_products dp ON fs.product_key = dp.product_key
GROUP BY dp.product_name, dp.category
ORDER BY total_final_amount DESC;

COMMENT ON VIEW vw_top_products IS 'Product performance ranked by revenue';

-- ── 3. Sales by City ─────────────────────────────────────────────────────────
CREATE OR REPLACE VIEW vw_sales_by_city AS
SELECT
    ds.city,
    ds.region,
    COUNT(fs.order_id)                  AS total_orders,
    COUNT(DISTINCT fs.customer_key)     AS unique_customers,
    SUM(fs.quantity)                    AS total_units,
    SUM(fs.revenue)                     AS gross_revenue,
    SUM(fs.final_amount)                AS total_final_amount,
    SUM(fs.profit)                      AS total_profit,
    ROUND(AVG(fs.profit_margin_pct),2)  AS avg_profit_margin_pct,
    ROUND(AVG(fs.final_amount),2)       AS avg_order_value,
    ROUND(SUM(fs.final_amount) * 100.0
          / NULLIF(SUM(SUM(fs.final_amount)) OVER (), 0), 2)
                                        AS revenue_share_pct,
    RANK() OVER (ORDER BY SUM(fs.final_amount) DESC) AS city_rank
FROM fact_sales fs
JOIN dim_stores ds ON fs.store_key = ds.store_key
GROUP BY ds.city, ds.region
ORDER BY total_final_amount DESC;

COMMENT ON VIEW vw_sales_by_city IS 'City-level sales with regional breakdown';

-- ── 4. Payment Mode Distribution ──────────────────────────────────────────────
CREATE OR REPLACE VIEW vw_payment_distribution AS
SELECT
    fs.payment_mode,
    COUNT(fs.order_id)                  AS total_orders,
    SUM(fs.final_amount)                AS total_final_amount,
    SUM(fs.profit)                      AS total_profit,
    ROUND(AVG(fs.final_amount),2)       AS avg_order_value,
    ROUND(COUNT(fs.order_id) * 100.0
          / NULLIF(SUM(COUNT(fs.order_id)) OVER (), 0), 2)
                                        AS order_share_pct,
    ROUND(SUM(fs.final_amount) * 100.0
          / NULLIF(SUM(SUM(fs.final_amount)) OVER (), 0), 2)
                                        AS revenue_share_pct
FROM fact_sales fs
GROUP BY fs.payment_mode
ORDER BY total_orders DESC;

COMMENT ON VIEW vw_payment_distribution IS 'Revenue and order split by payment method';

-- ── 5. Monthly Revenue Trends ─────────────────────────────────────────────────
CREATE OR REPLACE VIEW vw_monthly_trends AS
WITH monthly AS (
    SELECT
        order_year,
        order_month,
        TO_CHAR(MIN(order_date), 'Mon YYYY')    AS month_label,
        COUNT(order_id)                          AS total_orders,
        SUM(revenue)                             AS gross_revenue,
        SUM(final_amount)                        AS total_final_amount,
        SUM(profit)                              AS total_profit,
        ROUND(AVG(profit_margin_pct),2)          AS avg_margin_pct
    FROM fact_sales
    GROUP BY order_year, order_month
)
SELECT
    m.*,
    LAG(total_final_amount) OVER (ORDER BY order_year, order_month)
                                                 AS prev_month_revenue,
    ROUND(
        (total_final_amount - LAG(total_final_amount) OVER (ORDER BY order_year, order_month))
        * 100.0 /
        NULLIF(LAG(total_final_amount) OVER (ORDER BY order_year, order_month), 0),
    2)                                           AS mom_growth_pct
FROM monthly m
ORDER BY order_year, order_month;

COMMENT ON VIEW vw_monthly_trends IS 'Month-over-month revenue trends with growth %';

-- ── 6. Top Customers ─────────────────────────────────────────────────────────
CREATE OR REPLACE VIEW vw_top_customers AS
SELECT
    dc.customer_id,
    dc.city,
    COUNT(fs.order_id)                  AS total_orders,
    SUM(fs.quantity)                    AS total_units_purchased,
    SUM(fs.final_amount)                AS total_spend,
    SUM(fs.profit)                      AS total_profit_generated,
    ROUND(AVG(fs.final_amount),2)       AS avg_order_value,
    MIN(fs.order_date)                  AS first_order_date,
    MAX(fs.order_date)                  AS last_order_date,
    RANK() OVER (ORDER BY SUM(fs.final_amount) DESC) AS customer_rank
FROM fact_sales     fs
JOIN dim_customers  dc ON fs.customer_key = dc.customer_key
GROUP BY dc.customer_id, dc.city
ORDER BY total_spend DESC;

COMMENT ON VIEW vw_top_customers IS 'Customer lifetime value ranking';

-- ── 7. Profit Analysis by Product ─────────────────────────────────────────────
CREATE OR REPLACE VIEW vw_profit_analysis AS
SELECT
    dp.product_name,
    dp.category,
    COUNT(fs.order_id)                  AS total_orders,
    SUM(fs.revenue)                     AS gross_revenue,
    SUM(fs.cost)                        AS total_cogs,
    SUM(fs.profit)                      AS total_profit,
    ROUND(AVG(fs.profit_margin_pct),2)  AS avg_profit_margin_pct,
    MIN(fs.profit_margin_pct)           AS min_margin,
    MAX(fs.profit_margin_pct)           AS max_margin,
    CASE
        WHEN AVG(fs.profit_margin_pct) >= 30 THEN 'High Margin'
        WHEN AVG(fs.profit_margin_pct) >= 15 THEN 'Medium Margin'
        ELSE 'Low Margin'
    END                                 AS margin_tier
FROM fact_sales  fs
JOIN dim_products dp ON fs.product_key = dp.product_key
GROUP BY dp.product_name, dp.category
ORDER BY avg_profit_margin_pct DESC;

COMMENT ON VIEW vw_profit_analysis IS 'Profit margins and COGS by product';

-- ── 8. Quarterly Executive Summary ────────────────────────────────────────────
CREATE OR REPLACE VIEW vw_quarterly_summary AS
SELECT
    order_year                          AS year,
    order_quarter                       AS quarter,
    CONCAT('Q', order_quarter, '-', order_year) AS quarter_label,
    COUNT(DISTINCT order_id)            AS total_orders,
    COUNT(DISTINCT customer_key)        AS unique_customers,
    SUM(quantity)                       AS total_units,
    ROUND(SUM(revenue),2)               AS gross_revenue,
    ROUND(SUM(discount),2)              AS total_discount,
    ROUND(SUM(net_revenue),2)           AS net_revenue,
    ROUND(SUM(tax),2)                   AS total_tax,
    ROUND(SUM(final_amount),2)          AS total_final_amount,
    ROUND(SUM(cost),2)                  AS total_cost,
    ROUND(SUM(profit),2)                AS total_profit,
    ROUND(AVG(profit_margin_pct),2)     AS avg_profit_margin_pct,
    ROUND(AVG(final_amount),2)          AS avg_order_value
FROM fact_sales
GROUP BY order_year, order_quarter
ORDER BY order_year, order_quarter;

COMMENT ON VIEW vw_quarterly_summary IS 'Executive quarterly KPI summary';

-- ── 9. Order Size Distribution ────────────────────────────────────────────────
CREATE OR REPLACE VIEW vw_order_size_dist AS
SELECT
    order_size_bucket,
    COUNT(order_id)                     AS total_orders,
    SUM(final_amount)                   AS total_revenue,
    ROUND(AVG(final_amount),2)          AS avg_order_value,
    ROUND(COUNT(order_id) * 100.0
          / NULLIF(SUM(COUNT(order_id)) OVER (), 0), 2)
                                        AS order_share_pct,
    ROUND(SUM(final_amount) * 100.0
          / NULLIF(SUM(SUM(final_amount)) OVER (), 0), 2)
                                        AS revenue_share_pct
FROM fact_sales
GROUP BY order_size_bucket
ORDER BY total_revenue DESC;

COMMENT ON VIEW vw_order_size_dist IS 'Order value distribution by size bucket';
