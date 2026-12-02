-- Creates workspace.olist.dirty_orders: a copy of silver_orders with defects injected on purpose.
-- Run in the Databricks SQL Editor after the medallion pipeline (Project 1) has populated silver_orders.
--
-- Injected defects (rows are chosen by order_id order, so the counts are deterministic):
--   rows   1-25   customer_id set to NULL                       -> not_null          : 25 rows
--   rows  26-75   order_status set to 'teleported'              -> accepted_values   : 50 rows
--   rows  76-100  delivered one day BEFORE purchase             -> delivered_after_purchase : 25 rows
--   rows 101-125  customer_id points to a customer that is not in silver_customers -> relationships : 25 rows
--   rows 126-175  inserted twice                                -> unique(order_id)  : 100 rows (50 keys x 2)
-- Total rows: silver_orders + 50 duplicates.

CREATE OR REPLACE TABLE workspace.olist.dirty_orders AS
WITH numbered AS (
  SELECT *, ROW_NUMBER() OVER (ORDER BY order_id) AS rn
  FROM workspace.olist.silver_orders
),
injected AS (
  SELECT
    order_id,
    CASE WHEN rn <= 25 THEN NULL
         WHEN rn BETWEEN 101 AND 125 THEN CONCAT('ghost_', customer_id)
         ELSE customer_id END AS customer_id,
    CASE WHEN rn BETWEEN 26 AND 75 THEN 'teleported' ELSE order_status END AS order_status,
    order_purchase_ts,
    CASE WHEN rn BETWEEN 76 AND 100 THEN order_purchase_ts - INTERVAL 1 DAY
         ELSE order_delivered_customer_ts END AS order_delivered_customer_ts,
    rn
  FROM numbered
)
SELECT order_id, customer_id, order_status, order_purchase_ts, order_delivered_customer_ts FROM injected
UNION ALL
SELECT order_id, customer_id, order_status, order_purchase_ts, order_delivered_customer_ts FROM injected
WHERE rn BETWEEN 126 AND 175;
