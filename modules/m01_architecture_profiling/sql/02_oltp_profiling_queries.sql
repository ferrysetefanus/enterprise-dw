-- =============================================================================
-- NovaRetail Enterprise DW — Module 01
-- Reference Data Profiling queries against the OLTP source (pg-oltp).
--
-- These queries are read-only. Run them from:
--   docker compose -f infra/docker-compose.yml exec -T pg-oltp \
--     psql -U oltp_user -d novaretail_oltp
--
-- The four profiling categories covered here are the ones Kimball describes
-- in [ETL-TK] Chapter 3: row counts, null checks, cardinality, orphan foreign
-- keys, plus date-range and value-distribution checks used in the lab.
-- =============================================================================

-- ---------------------------------------------------------------------------
-- 1. Row count per source table (population baseline)
-- ---------------------------------------------------------------------------
SELECT 'categories' AS table_name, COUNT(*) AS row_count FROM public.categories
UNION ALL SELECT 'products', COUNT(*) FROM public.products
UNION ALL SELECT 'stores', COUNT(*) FROM public.stores
UNION ALL SELECT 'employees', COUNT(*) FROM public.employees
UNION ALL SELECT 'pos_transactions', COUNT(*) FROM public.pos_transactions
UNION ALL SELECT 'pos_transaction_items', COUNT(*) FROM public.pos_transaction_items
UNION ALL SELECT 'ecom_orders', COUNT(*) FROM public.ecom_orders
UNION ALL SELECT 'ecom_order_items', COUNT(*) FROM public.ecom_order_items
UNION ALL SELECT 'inventory_snapshots', COUNT(*) FROM public.inventory_snapshots
UNION ALL SELECT 'purchase_orders', COUNT(*) FROM public.purchase_orders
UNION ALL SELECT 'purchase_order_items', COUNT(*) FROM public.purchase_order_items
ORDER BY table_name;

-- ---------------------------------------------------------------------------
-- 2. Null / blank checks on business keys and required attributes
-- ---------------------------------------------------------------------------
SELECT
    'products' AS source_table,
    COUNT(*) AS row_count,
    COUNT(*) FILTER (WHERE sku_code IS NULL) AS null_sku_code,
    COUNT(*) FILTER (WHERE product_name IS NULL OR btrim(product_name) = '') AS blank_product_name,
    COUNT(*) FILTER (WHERE category_id IS NULL) AS null_category_id
FROM public.products;

SELECT
    'pos_transaction_items' AS source_table,
    COUNT(*) AS row_count,
    COUNT(*) FILTER (WHERE sku_code IS NULL) AS null_sku_code,
    COUNT(*) FILTER (WHERE quantity IS NULL OR quantity <= 0) AS invalid_quantity,
    COUNT(*) FILTER (WHERE unit_price IS NULL OR unit_price <= 0) AS invalid_unit_price
FROM public.pos_transaction_items;

-- ---------------------------------------------------------------------------
-- 3. Cardinality / distinct-value checks (dimension candidate keys)
-- ---------------------------------------------------------------------------
SELECT
    'products' AS source_table,
    COUNT(DISTINCT sku_code) AS distinct_sku_code,
    COUNT(DISTINCT category_id) AS distinct_category_id,
    COUNT(DISTINCT price_tier) AS distinct_price_tier
FROM public.products;

SELECT
    'stores' AS source_table,
    COUNT(DISTINCT store_code) AS distinct_store_code,
    COUNT(DISTINCT region) AS distinct_region,
    COUNT(DISTINCT store_type) AS distinct_store_type
FROM public.stores;

-- ---------------------------------------------------------------------------
-- 4. Orphan foreign-key checks (referential integrity before staging)
-- ---------------------------------------------------------------------------
SELECT
    'pos_transaction_items -> products' AS relationship,
    COUNT(*) AS orphan_rows
FROM public.pos_transaction_items i
LEFT JOIN public.products p ON p.sku_code = i.sku_code
WHERE i.sku_code IS NOT NULL AND p.sku_code IS NULL;

SELECT
    'pos_transactions -> stores' AS relationship,
    COUNT(*) AS orphan_rows
FROM public.pos_transactions t
LEFT JOIN public.stores s ON s.store_id = t.store_id
WHERE s.store_id IS NULL;

SELECT
    'products -> categories' AS relationship,
    COUNT(*) AS orphan_rows
FROM public.products p
LEFT JOIN public.categories c ON c.category_id = p.category_id
WHERE c.category_id IS NULL;

-- ---------------------------------------------------------------------------
-- 5. Date-range / time-span checks (drives dim_date and incremental loads)
-- ---------------------------------------------------------------------------
SELECT
    'pos_transactions' AS source_table,
    MIN(transaction_ts)::date AS min_date,
    MAX(transaction_ts)::date AS max_date,
    COUNT(DISTINCT transaction_ts::date) AS distinct_days
FROM public.pos_transactions;

SELECT
    'ecom_orders' AS source_table,
    MIN(order_ts)::date AS min_date,
    MAX(order_ts)::date AS max_date,
    COUNT(*) FILTER (WHERE delivered_ts IS NOT NULL) AS delivered_orders
FROM public.ecom_orders;

-- ---------------------------------------------------------------------------
-- 6. Value-distribution checks (low-cardinality attributes -> junk dimension)
-- ---------------------------------------------------------------------------
SELECT
    payment_method,
    delivery_type,
    is_gift_wrapped,
    receipt_type,
    COUNT(*) AS row_count
FROM public.pos_transactions
GROUP BY payment_method, delivery_type, is_gift_wrapped, receipt_type
ORDER BY row_count DESC;
