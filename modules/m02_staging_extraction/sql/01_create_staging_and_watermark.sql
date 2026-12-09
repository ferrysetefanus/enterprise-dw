-- =============================================================================
-- Modul 02 - Staging Area, Incremental Watermark & Multi-Source Extraction
-- Target: PostgreSQL DW (novaretail_dw)
-- =============================================================================

CREATE TABLE IF NOT EXISTS meta.etl_watermark (
    source_name        VARCHAR(80) PRIMARY KEY,
    last_watermark_ts  TIMESTAMP   NOT NULL DEFAULT TIMESTAMP '1970-01-01 00:00:00',
    last_batch_name    VARCHAR(50) NOT NULL DEFAULT 'seed',
    updated_at         TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
);

INSERT INTO meta.etl_watermark (source_name)
VALUES
    ('categories'), ('products'), ('stores'), ('employees'),
    ('pos_transactions'), ('pos_transaction_items'),
    ('ecom_orders'), ('ecom_order_items'),
    ('inventory_snapshots'), ('purchase_orders'), ('purchase_order_items'),
    ('crm_customers'), ('promotions'), ('vendor_catalog'), ('fx_rates')
ON CONFLICT (source_name) DO NOTHING;

-- -----------------------------------------------------------------------------
-- OLTP mirror staging tables. Source columns are preserved exactly; technical
-- columns are appended. No PK/FK constraints are added because staging must be
-- able to hold dirty day3 rows for the DQ module.
-- -----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS stg.categories (
    category_id        INTEGER,
    category_code      VARCHAR(40),
    category_name      VARCHAR(120),
    parent_category_id INTEGER,
    updated_at         TIMESTAMP,
    _batch_name        VARCHAR(50) NOT NULL,
    _extracted_at      TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS stg.products (
    product_id    INTEGER,
    sku_code      VARCHAR(40),
    product_name  VARCHAR(180),
    brand         VARCHAR(80),
    category_id   INTEGER,
    unit_cost     NUMERIC(14, 2),
    unit_price    NUMERIC(14, 2),
    price_tier    VARCHAR(20),
    launch_date   DATE,
    is_active     BOOLEAN,
    updated_at    TIMESTAMP,
    _batch_name   VARCHAR(50) NOT NULL,
    _extracted_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS stg.stores (
    store_id     INTEGER,
    store_code   VARCHAR(30),
    store_name   VARCHAR(120),
    store_type   VARCHAR(20),
    city         VARCHAR(80),
    region       VARCHAR(30),
    manager_name VARCHAR(120),
    open_date    DATE,
    updated_at   TIMESTAMP,
    _batch_name  VARCHAR(50) NOT NULL,
    _extracted_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS stg.employees (
    employee_id   INTEGER,
    employee_code VARCHAR(30),
    full_name     VARCHAR(120),
    role_title    VARCHAR(80),
    store_id      INTEGER,
    hire_date     DATE,
    is_active     BOOLEAN,
    updated_at    TIMESTAMP,
    _batch_name   VARCHAR(50) NOT NULL,
    _extracted_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS stg.pos_transactions (
    transaction_id     BIGINT,
    transaction_number VARCHAR(50),
    transaction_ts     TIMESTAMP,
    store_id           INTEGER,
    customer_code      VARCHAR(30),
    employee_id        INTEGER,
    channel_code       VARCHAR(20),
    payment_method     VARCHAR(30),
    delivery_type      VARCHAR(30),
    is_gift_wrapped    BOOLEAN,
    receipt_type       VARCHAR(20),
    is_deleted         BOOLEAN,
    updated_at         TIMESTAMP,
    _batch_name        VARCHAR(50) NOT NULL,
    _extracted_at      TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS stg.pos_transaction_items (
    transaction_item_id BIGINT,
    transaction_id      BIGINT,
    line_number         INTEGER,
    sku_code            VARCHAR(40),
    promotion_code      VARCHAR(30),
    quantity            INTEGER,
    unit_price          NUMERIC(14, 2),
    discount_amount     NUMERIC(14, 2),
    updated_at          TIMESTAMP,
    _batch_name         VARCHAR(50) NOT NULL,
    _extracted_at       TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS stg.ecom_orders (
    order_id       BIGINT,
    order_number   VARCHAR(50),
    customer_code  VARCHAR(30),
    channel_code   VARCHAR(20),
    promotion_code VARCHAR(30),
    order_ts       TIMESTAMP,
    paid_ts        TIMESTAMP,
    packed_ts      TIMESTAMP,
    shipped_ts     TIMESTAMP,
    delivered_ts   TIMESTAMP,
    returned_ts    TIMESTAMP,
    order_status   VARCHAR(20),
    updated_at     TIMESTAMP,
    _batch_name    VARCHAR(50) NOT NULL,
    _extracted_at  TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS stg.ecom_order_items (
    order_item_id  BIGINT,
    order_id       BIGINT,
    line_number    INTEGER,
    sku_code       VARCHAR(40),
    quantity       INTEGER,
    unit_price     NUMERIC(14, 2),
    discount_amount NUMERIC(14, 2),
    updated_at     TIMESTAMP,
    _batch_name    VARCHAR(50) NOT NULL,
    _extracted_at  TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS stg.inventory_snapshots (
    snapshot_date DATE,
    store_id      INTEGER,
    product_id    INTEGER,
    qty_on_hand   INTEGER,
    qty_reserved  INTEGER,
    unit_cost     NUMERIC(14, 2),
    reorder_point INTEGER,
    updated_at    TIMESTAMP,
    _batch_name   VARCHAR(50) NOT NULL,
    _extracted_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS stg.purchase_orders (
    po_id                  BIGINT,
    po_number              VARCHAR(50),
    vendor_code            VARCHAR(30),
    warehouse_store_id     INTEGER,
    buyer_employee_id      INTEGER,
    po_date                DATE,
    expected_delivery_date DATE,
    currency_code          VARCHAR(3),
    header_freight_amount  NUMERIC(16, 2),
    po_status              VARCHAR(20),
    updated_at             TIMESTAMP,
    _batch_name            VARCHAR(50) NOT NULL,
    _extracted_at          TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS stg.purchase_order_items (
    po_item_id      BIGINT,
    po_id           BIGINT,
    line_number     INTEGER,
    sku_code        VARCHAR(40),
    ordered_qty     INTEGER,
    received_qty    INTEGER,
    unit_cost_local NUMERIC(14, 2),
    updated_at      TIMESTAMP,
    _batch_name     VARCHAR(50) NOT NULL,
    _extracted_at   TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
);

-- -----------------------------------------------------------------------------
-- Flat-file staging tables (CSV & JSON drops).
-- -----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS stg.crm_customers (
    customer_code     VARCHAR(30),
    full_name         VARCHAR(120),
    email             VARCHAR(180),
    city              VARCHAR(80),
    region            VARCHAR(30),
    birth_year        INTEGER,
    age_band          VARCHAR(30),
    income_tier       VARCHAR(30),
    loyalty_tier      VARCHAR(30),
    rfm_segment       VARCHAR(40),
    segment_groups    VARCHAR(200),
    registration_date DATE,
    updated_at        TIMESTAMP,
    _batch_name       VARCHAR(50) NOT NULL,
    _extracted_at     TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS stg.promotions (
    promotion_code  VARCHAR(30),
    promotion_name  VARCHAR(120),
    promo_type      VARCHAR(30),
    discount_pct    INTEGER,
    start_date      DATE,
    end_date        DATE,
    eligible_skus   TEXT,
    eligible_stores TEXT,
    updated_at      TIMESTAMP,
    _batch_name     VARCHAR(50) NOT NULL,
    _extracted_at   TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS stg.vendor_catalog (
    vendor_code         VARCHAR(30),
    vendor_name         VARCHAR(120),
    country             VARCHAR(60),
    payment_terms_days  INTEGER,
    preferred_currency  VARCHAR(3),
    rating_tier         VARCHAR(10),
    updated_at          TIMESTAMP,
    _batch_name         VARCHAR(50) NOT NULL,
    _extracted_at       TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS stg.fx_rates (
    rate_date      DATE,
    from_currency  VARCHAR(3),
    to_currency    VARCHAR(3),
    exchange_rate  NUMERIC(18, 8),
    _batch_name    VARCHAR(50) NOT NULL,
    _extracted_at  TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX IF NOT EXISTS idx_stg_products_batch ON stg.products (_batch_name);
CREATE INDEX IF NOT EXISTS idx_stg_pos_tx_batch ON stg.pos_transactions (_batch_name);
CREATE INDEX IF NOT EXISTS idx_stg_pos_items_batch ON stg.pos_transaction_items (_batch_name);
CREATE INDEX IF NOT EXISTS idx_stg_ecom_orders_batch ON stg.ecom_orders (_batch_name);
CREATE INDEX IF NOT EXISTS idx_stg_ecom_items_batch ON stg.ecom_order_items (_batch_name);
CREATE INDEX IF NOT EXISTS idx_stg_inventory_batch ON stg.inventory_snapshots (_batch_name);
