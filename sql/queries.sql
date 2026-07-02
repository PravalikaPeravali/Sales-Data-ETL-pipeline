-- ============================================================
--  sql/queries.sql
--  Ad-hoc analytical queries for data exploration
-- ============================================================

SET search_path TO sales, public;

-- 1. Get the latest pipeline run status
SELECT * FROM etl_run_log ORDER BY run_date DESC LIMIT 5;

-- 2. Which days had the highest failure rate during validation?
SELECT 
    run_date,
    total_extracted,
    total_invalid,
    ROUND((total_invalid::NUMERIC / NULLIF(total_extracted, 0)) * 100, 2) as invalid_pct,
    error_message
FROM etl_run_log
ORDER BY invalid_pct DESC NULLS LAST
LIMIT 10;

-- 3. Top 5 selling products of all time
SELECT * FROM vw_top_products LIMIT 5;

-- 4. Revenue by region
SELECT 
    region,
    SUM(total_final_amount) as regional_revenue,
    SUM(total_profit) as regional_profit
FROM vw_sales_by_city
GROUP BY region
ORDER BY regional_revenue DESC;

-- 5. Sales performance on weekends vs weekdays
SELECT 
    is_weekend,
    COUNT(order_id) as total_orders,
    SUM(revenue) as total_revenue,
    ROUND(AVG(final_amount), 2) as avg_order_value
FROM fact_sales fs
JOIN dim_date dd ON fs.date_key = dd.date_key
GROUP BY is_weekend;

-- 6. Find high-value customers (spent > 100,000)
SELECT 
    customer_id, 
    city, 
    total_orders, 
    total_spend
FROM vw_top_customers
WHERE total_spend > 100000
ORDER BY total_spend DESC;
