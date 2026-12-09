-- =============================================================================
-- Modul 01 - Koleksi query Data Profiling OLTP (Kimball ETL Subsystem 1)
-- Jalankan terhadap database novaretail_oltp (pg-oltp) setelah checkpoint m01.
-- =============================================================================

-- 1. Row count seluruh tabel sumber (Day 1 baseline).
SELECT 'categories' AS table_name, COUNT(*) AS row_count FROM categories
UNION ALL SELECT 'products', COUNT(*) FROM products
UNION ALL SELECT 'stores', COUNT(*) FROM stores
UNION ALL SELECT 'employees', COUNT(*) FROM employees
UNION ALL SELECT 'pos_transactions', COUNT(*) FROM pos_transactions
UNION ALL SELECT 'pos_transaction_items', COUNT(*) FROM pos_transaction_items
UNION ALL SELECT 'ecom_orders', COUNT(*) FROM ecom_orders
UNION ALL SELECT 'ecom_order_items', COUNT(*) FROM ecom_order_items
UNION ALL SELECT 'inventory_snapshots', COUNT(*) FROM inventory_snapshots
UNION ALL SELECT 'purchase_orders', COUNT(*) FROM purchase_orders
UNION ALL SELECT 'purchase_order_items', COUNT(*) FROM purchase_order_items
ORDER BY table_name;

-- 2. NULL check pada natural/business key dan foreign key penting.
SELECT
    COUNT(*)                                        AS product_rows,
    COUNT(*) FILTER (WHERE sku_code IS NULL)        AS null_sku_code,
    COUNT(*) FILTER (WHERE product_name IS NULL)    AS null_product_name,
    COUNT(*) FILTER (WHERE category_id IS NULL)     AS null_category_id,
    COUNT(*) FILTER (WHERE unit_price IS NULL)      AS null_unit_price,
    COUNT(*) FILTER (WHERE unit_price <= 0)         AS non_positive_unit_price
FROM products;

SELECT
    COUNT(*)                                        AS pos_item_rows,
    COUNT(*) FILTER (WHERE sku_code IS NULL)        AS null_sku_code,
    COUNT(*) FILTER (WHERE transaction_id IS NULL)  AS null_transaction_id,
    COUNT(*) FILTER (WHERE unit_price IS NULL)      AS null_unit_price,
    COUNT(*) FILTER (WHERE unit_price <= 0)         AS non_positive_unit_price,
    COUNT(*) FILTER (WHERE quantity <= 0)           AS non_positive_quantity
FROM pos_transaction_items;

-- 3. Cardinality / distribusi nilai.
SELECT region, COUNT(*) AS stores FROM stores GROUP BY region ORDER BY region;
SELECT price_tier, COUNT(*) AS products FROM products GROUP BY price_tier ORDER BY price_tier;
SELECT channel_code, COUNT(*) AS transactions FROM pos_transactions GROUP BY channel_code ORDER BY channel_code;
SELECT payment_method, COUNT(*) AS transactions FROM pos_transactions GROUP BY payment_method ORDER BY payment_method;

-- 4. Orphan foreign key check.
SELECT COUNT(*) AS orphan_product_category
FROM products p
LEFT JOIN categories c ON c.category_id = p.category_id
WHERE c.category_id IS NULL;

SELECT COUNT(*) AS orphan_pos_item_sku
FROM pos_transaction_items i
LEFT JOIN products p ON p.sku_code = i.sku_code
WHERE i.sku_code IS NOT NULL
  AND p.sku_code IS NULL;

SELECT COUNT(*) AS orphan_pos_transaction_store
FROM pos_transactions t
LEFT JOIN stores s ON s.store_id = t.store_id
WHERE s.store_id IS NULL;

SELECT COUNT(*) AS orphan_ecom_order_item
FROM ecom_order_items i
LEFT JOIN ecom_orders o ON o.order_id = i.order_id
WHERE o.order_id IS NULL;

-- 5. Date range dan freshness sumber transaksi.
SELECT
    MIN(transaction_ts)::date AS first_transaction_date,
    MAX(transaction_ts)::date AS last_transaction_date,
    MIN(updated_at)           AS first_updated_at,
    MAX(updated_at)           AS last_updated_at
FROM pos_transactions;

SELECT
    MIN(order_ts)::date AS first_order_date,
    MAX(order_ts)::date AS last_order_date
FROM ecom_orders;

-- 6. Duplicate check pada natural key.
SELECT order_number, COUNT(*) AS duplicates
FROM ecom_orders
GROUP BY order_number
HAVING COUNT(*) > 1;

SELECT sku_code, COUNT(*) AS duplicates
FROM products
GROUP BY sku_code
HAVING COUNT(*) > 1;

-- 7. Profil metrik yang dipakai pipeline pl_m01_source_profile.hpl.
--    Hasil Day 1: products 150 baris, 0 NULL sku_code,
--    unit_price min 33836.99 dan max 3096012.96.
SELECT
    COUNT(*)                                    AS row_count,
    COUNT(*) FILTER (WHERE sku_code IS NULL)    AS null_key_count,
    MIN(unit_price)                             AS min_metric_val,
    MAX(unit_price)                             AS max_metric_val
FROM products;

--    Hasil Day 1: 21000 baris, 0 NULL sku_code, min/max unit_price sama.
SELECT
    COUNT(*)                                    AS row_count,
    COUNT(*) FILTER (WHERE sku_code IS NULL)    AS null_key_count,
    MIN(unit_price)                             AS min_metric_val,
    MAX(unit_price)                             AS max_metric_val
FROM pos_transaction_items;
