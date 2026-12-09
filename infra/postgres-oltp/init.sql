-- =============================================================================
-- NovaRetail OLTP source system (pg-oltp / novaretail_oltp / public)
-- Phase 00 initial DDL. All 11 operational tables are intentionally kept in
-- Third Normal Form; surrogate keys are database generated identities.
-- =============================================================================

CREATE TABLE IF NOT EXISTS categories (
    category_id        SERIAL PRIMARY KEY,
    category_code      VARCHAR(40)  NOT NULL UNIQUE,
    category_name      VARCHAR(120) NOT NULL,
    parent_category_id INTEGER      REFERENCES categories (category_id),
    updated_at         TIMESTAMP    NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS products (
    product_id    SERIAL PRIMARY KEY,
    sku_code      VARCHAR(40)  NOT NULL UNIQUE,
    product_name  VARCHAR(180) NOT NULL,
    brand         VARCHAR(80)  NOT NULL,
    category_id   INTEGER      NOT NULL REFERENCES categories (category_id),
    unit_cost     NUMERIC(14, 2) NOT NULL CHECK (unit_cost >= 0),
    unit_price    NUMERIC(14, 2) NOT NULL CHECK (unit_price >= 0),
    price_tier    VARCHAR(20)  NOT NULL,
    launch_date   DATE         NOT NULL,
    is_active     BOOLEAN      NOT NULL DEFAULT TRUE,
    updated_at    TIMESTAMP    NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS stores (
    store_id     SERIAL PRIMARY KEY,
    store_code   VARCHAR(30) NOT NULL UNIQUE,
    store_name   VARCHAR(120) NOT NULL,
    store_type   VARCHAR(20) NOT NULL CHECK (store_type IN ('POS', 'Warehouse', 'OnlineHub')),
    city         VARCHAR(80) NOT NULL,
    region       VARCHAR(30) NOT NULL CHECK (region IN ('Java', 'Sumatra', 'Kalimantan', 'Sulawesi')),
    manager_name VARCHAR(120) NOT NULL,
    open_date    DATE NOT NULL,
    updated_at   TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS employees (
    employee_id   SERIAL PRIMARY KEY,
    employee_code VARCHAR(30) NOT NULL UNIQUE,
    full_name     VARCHAR(120) NOT NULL,
    role_title    VARCHAR(80) NOT NULL,
    store_id      INTEGER NOT NULL REFERENCES stores (store_id),
    hire_date     DATE NOT NULL,
    is_active     BOOLEAN NOT NULL DEFAULT TRUE,
    updated_at    TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
);

-- store_id intentionally has no FK constraint: Day 3 injects one orphan
-- store_id = 9999 row to exercise the DQ orphan screen (Kimball Subsystem 3/4).
CREATE TABLE IF NOT EXISTS pos_transactions (
    transaction_id   BIGSERIAL PRIMARY KEY,
    transaction_number VARCHAR(50) NOT NULL UNIQUE,
    transaction_ts   TIMESTAMP NOT NULL,
    store_id         INTEGER NOT NULL,
    customer_code    VARCHAR(30) NOT NULL,
    employee_id      INTEGER REFERENCES employees (employee_id),
    channel_code     VARCHAR(20) NOT NULL,
    payment_method   VARCHAR(30) NOT NULL,
    delivery_type    VARCHAR(30) NOT NULL,
    is_gift_wrapped  BOOLEAN NOT NULL DEFAULT FALSE,
    receipt_type     VARCHAR(20) NOT NULL DEFAULT 'SALE',
    is_deleted       BOOLEAN NOT NULL DEFAULT FALSE,
    updated_at       TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS pos_transaction_items (
    transaction_item_id BIGSERIAL PRIMARY KEY,
    transaction_id      BIGINT NOT NULL REFERENCES pos_transactions (transaction_id) ON DELETE CASCADE,
    line_number         INTEGER NOT NULL,
    sku_code            VARCHAR(40),
    promotion_code      VARCHAR(30),
    quantity            INTEGER NOT NULL,
    unit_price          NUMERIC(14, 2) NOT NULL,
    discount_amount     NUMERIC(14, 2) NOT NULL DEFAULT 0,
    updated_at          TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    UNIQUE (transaction_id, line_number)
);

CREATE TABLE IF NOT EXISTS ecom_orders (
    order_id        BIGSERIAL PRIMARY KEY,
    order_number    VARCHAR(50) NOT NULL UNIQUE,
    customer_code   VARCHAR(30) NOT NULL,
    channel_code    VARCHAR(20) NOT NULL,
    promotion_code  VARCHAR(30),
    order_ts        TIMESTAMP NOT NULL,
    paid_ts         TIMESTAMP,
    packed_ts       TIMESTAMP,
    shipped_ts      TIMESTAMP,
    delivered_ts    TIMESTAMP,
    returned_ts     TIMESTAMP,
    order_status    VARCHAR(20) NOT NULL,
    updated_at      TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS ecom_order_items (
    order_item_id  BIGSERIAL PRIMARY KEY,
    order_id       BIGINT NOT NULL REFERENCES ecom_orders (order_id) ON DELETE CASCADE,
    line_number    INTEGER NOT NULL,
    sku_code       VARCHAR(40),
    quantity       INTEGER NOT NULL,
    unit_price     NUMERIC(14, 2) NOT NULL,
    discount_amount NUMERIC(14, 2) NOT NULL DEFAULT 0,
    updated_at     TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    UNIQUE (order_id, line_number)
);

CREATE TABLE IF NOT EXISTS inventory_snapshots (
    snapshot_date DATE NOT NULL,
    store_id      INTEGER NOT NULL REFERENCES stores (store_id),
    product_id    INTEGER NOT NULL REFERENCES products (product_id),
    qty_on_hand   INTEGER NOT NULL,
    qty_reserved  INTEGER NOT NULL DEFAULT 0,
    unit_cost     NUMERIC(14, 2) NOT NULL,
    reorder_point INTEGER NOT NULL DEFAULT 0,
    updated_at    TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (snapshot_date, store_id, product_id)
);

CREATE TABLE IF NOT EXISTS purchase_orders (
    po_id                  BIGSERIAL PRIMARY KEY,
    po_number              VARCHAR(50) NOT NULL UNIQUE,
    vendor_code            VARCHAR(30) NOT NULL,
    warehouse_store_id     INTEGER NOT NULL REFERENCES stores (store_id),
    buyer_employee_id      INTEGER REFERENCES employees (employee_id),
    po_date                DATE NOT NULL,
    expected_delivery_date DATE NOT NULL,
    currency_code          VARCHAR(3) NOT NULL CHECK (currency_code IN ('IDR', 'USD', 'EUR')),
    header_freight_amount  NUMERIC(16, 2) NOT NULL CHECK (header_freight_amount >= 0),
    po_status              VARCHAR(20) NOT NULL,
    updated_at             TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS purchase_order_items (
    po_item_id      BIGSERIAL PRIMARY KEY,
    po_id           BIGINT NOT NULL REFERENCES purchase_orders (po_id) ON DELETE CASCADE,
    line_number     INTEGER NOT NULL,
    sku_code        VARCHAR(40) NOT NULL,
    ordered_qty     INTEGER NOT NULL CHECK (ordered_qty > 0),
    received_qty    INTEGER NOT NULL DEFAULT 0 CHECK (received_qty >= 0),
    unit_cost_local NUMERIC(14, 2) NOT NULL,
    updated_at      TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    UNIQUE (po_id, line_number)
);

-- Incremental extraction / profiling indexes
CREATE INDEX IF NOT EXISTS idx_products_updated_at          ON products (updated_at);
CREATE INDEX IF NOT EXISTS idx_stores_updated_at            ON stores (updated_at);
CREATE INDEX IF NOT EXISTS idx_employees_updated_at         ON employees (updated_at);
CREATE INDEX IF NOT EXISTS idx_categories_updated_at        ON categories (updated_at);
CREATE INDEX IF NOT EXISTS idx_pos_tx_updated_at            ON pos_transactions (updated_at);
CREATE INDEX IF NOT EXISTS idx_pos_tx_ts                    ON pos_transactions (transaction_ts);
CREATE INDEX IF NOT EXISTS idx_pos_items_updated_at         ON pos_transaction_items (updated_at);
CREATE INDEX IF NOT EXISTS idx_pos_items_sku                ON pos_transaction_items (sku_code);
CREATE INDEX IF NOT EXISTS idx_ecom_orders_updated_at       ON ecom_orders (updated_at);
CREATE INDEX IF NOT EXISTS idx_ecom_orders_order_ts         ON ecom_orders (order_ts);
CREATE INDEX IF NOT EXISTS idx_ecom_items_updated_at        ON ecom_order_items (updated_at);
CREATE INDEX IF NOT EXISTS idx_inventory_updated_at         ON inventory_snapshots (updated_at);
CREATE INDEX IF NOT EXISTS idx_po_updated_at                ON purchase_orders (updated_at);
CREATE INDEX IF NOT EXISTS idx_po_items_updated_at          ON purchase_order_items (updated_at);
