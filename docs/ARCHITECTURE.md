# Arsitektur Teknis & Kontrak Skema — NovaRetail Enterprise DW

Dokumen ini adalah **Single Source of Truth (SSOT)** teknis bagi seluruh AI agent dan peserta course. Semua penamaan service Docker, database, skema, tabel, kolom kunci, variabel Apache Hop, dan struktur folder **wajib** mengikuti kontrak di dokumen ini agar seluruh modul (Phase 00–12) saling terhubung tanpa konflik.

---

## 1. Topologi Sistem & Stack Docker Compose

Seluruh platform berjalan di atas **Docker Compose** (nol instalasi Java/PostgreSQL/Superset di host Windows).

```mermaid
flowchart LR
    subgraph Sources["Source Systems"]
        OLTP["pg-oltp (PostgreSQL 16)<br/>Port 5433 -> 5432<br/>POS, E-Com, Inventory, PO"]
        FILES["data/landing/<br/>CSV & JSON Drops<br/>CRM, Promo, Vendor, FX"]
    end

    subgraph ETL["Back Room — Apache Hop"]
        HOPWEB["hop-web (Apache Hop Web UI)<br/>Port 8080<br/>Interactive Lab GUI"]
        HOPCLI["hop-cli (Apache Hop Runner)<br/>Headless hop-run.sh<br/>Automation & Verification"]
    end

    subgraph DW["PostgreSQL 16 Data Warehouse (pg-dw :5434 -> 5432)"]
        STG["schema: stg<br/>Raw Staging"]
        DQ["schema: dq<br/>Error Event & Quarantine"]
        ODS["schema: ods<br/>Cleansed & Conformed"]
        DWS["schema: dw<br/>Star Schema, Bridges, Aggs"]
        META["schema: meta<br/>Watermarks, Batch & Recon"]
    end

    subgraph BI["Front Room — Apache Superset"]
        SUPERSET["superset (Apache Superset)<br/>Port 8088<br/>Semantic Layer, RLS, Dashboards"]
    end

    OLTP --> HOPWEB
    FILES --> HOPWEB
    OLTP --> HOPCLI
    FILES --> HOPCLI
    HOPWEB --> STG
    HOPCLI --> STG
    STG --> DQ
    STG --> ODS
    ODS --> DWS
    HOPCLI --> META
    DWS --> SUPERSET
    DQ --> SUPERSET
    META --> SUPERSET
```

### Daftar Service & Port Kontrak (`infra/docker-compose.yml`)

| Service Name | Image (Pinned) | Host Port | Container Port | Fungsi |
|---|---|---:|---:|---|
| `pg-oltp` | `postgres:16-alpine` | `5433` | `5432` | Database OLTP sumber (`novaretail_oltp`) |
| `pg-dw` | `postgres:16-alpine` | `5434` | `5432` | Database Data Warehouse (`novaretail_dw`) |
| `hop-web` | `apache/hop-web:2.10.0` | `8080` | `8080` | Apache Hop GUI di browser (`http://localhost:8080/ui`) |
| `hop-cli` | `apache/hop:2.10.0` | — | — | Runner headless `hop-run.sh` untuk eksekusi & auto-verifier (profile/on-demand `docker compose run --rm hop-cli ...`) |
| `superset` | `apache/superset:4.1.1` *(atau custom Dockerfile dengan `psycopg2-binary`)* | `8088` | `8088` | Apache Superset BI (`http://localhost:8088`, admin/admin) |

> **Catatan Teknis Penting (Docker on Windows)**:
> - Kredensial standar dev disimpan di `.env` (dengan `.env.example` di-commit ke git):
>   - `OLTP_DB=novaretail_oltp`, `OLTP_USER=oltp_user`, `OLTP_PASSWORD=oltp_pass`
>   - `DW_DB=novaretail_dw`, `DW_USER=dw_user`, `DW_PASSWORD=dw_pass`
>   - `SUPERSET_ADMIN_USER=admin`, `SUPERSET_ADMIN_PASSWORD=admin`
> - Volume bind mounts untuk Apache Hop:
>   - `../hop/project` -> `/files/project` (berisi `project-config.json`, `metadata/`, `workspace/` untuk pekerjaan peserta, dan `solution/` untuk solusi terverifikasi)
>   - `../data/landing` -> `/files/data/landing` (file CSV/JSON sumber harian)
> - PostgreSQL JDBC driver (`postgresql-*.jar`) sudah tersedia di image resmi `apache/hop` dan `apache/hop-web`, pastikan terverifikasi di Phase 00.
> - Gunakan `psql` di dalam container `pg-dw` / `pg-oltp` atau Python `psycopg` di host/container agar skrip verifikasi tidak bergantung pada klien PostgreSQL di Windows.

---

## 2. Struktur Direktori Repositori Target

```text
enterprise-dw/
├── docs/                          # Kurikulum, Arsitektur, Development Plan & Task Specs
│   ├── CURRICULUM.md
│   ├── ARCHITECTURE.md
│   ├── DEVELOPMENT_PLAN.md
│   └── tasks/
│       ├── PHASE_00_infra_and_data_gen.md
│       └── ... PHASE_12_enterprise_superset.md
├── infra/                         # Docker Compose, Superset bootstrap, DB init SQL
│   ├── docker-compose.yml
│   ├── .env.example
│   ├── postgres-oltp/init.sql
│   ├── postgres-dw/init.sql
│   └── superset/
│       ├── Dockerfile
│       ├── superset_config.py
│       └── bootstrap.sh
├── data/
│   └── landing/                   # Output CSV/JSON per batch (day1/, day2/, day3/, day3b/)
├── hop/
│   └── project/                   # Apache Hop Project Root (${PROJECT_HOME} = /files/project)
│       ├── project-config.json
│       ├── env-dev.json
│       ├── metadata/
│       │   ├── rdbms/             # oltp_db.json, dw_db.json
│       │   └── pipeline-run-configuration/local.json
│       ├── workspace/             # Folder kerja kosong/starter tempat peserta membangun pipeline sendiri
│       └── solution/              # Solusi .hpl & .hwf terverifikasi per modul (m01/ .. m11/)
├── modules/                       # Materi Course (1 folder per modul)
│   ├── m01_architecture_profiling/
│   │   ├── README.md              # Ringkasan teori Kimball + peta bab PDF + tujuan belajar
│   │   ├── LAB.md                 # Panduan hands-on step-by-step (SQL, Hop UI, Superset)
│   │   ├── sql/                   # Starter & solution SQL DDL/queries
│   │   ├── solution/              # Reference solution & Superset export (bila ada)
│   │   └── verify.py              # Auto-verifier independen (pass/fail per kriteria)
│   ├── m02_staging_extraction/
│   └── ... m12_enterprise_superset/
├── scripts/
│   ├── data_generator.py          # Generator data deterministik multi-source & multi-day
│   ├── checkpoint.py              # Reset state DW/OLTP ke checkpoint pra-modul mana pun
│   ├── verifier_lib.py            # Shared helper untuk koneksi PG, run Hop CLI, assertions
│   └── run_all_tests.py           # End-to-end smoke & regression runner untuk seluruh solution
└── resource/                      # Dua PDF buku Kimball (read-only reference)
```

---

## 3. Kontrak Skema Database

### 3.1 Source OLTP (`pg-oltp` / database `novaretail_oltp`, schema `public`)

Tabel operasional 3NF yang menyimulasikan sistem transaksi NovaRetail:

| Tabel OLTP | Primary Key | Kolom Kunci Bisnis & Audit | Keterangan |
|---|---|---|---|
| `categories` | `category_id` | `category_code`, `category_name`, `parent_category_id` (self-ref FK, variable depth 2–4 level), `updated_at` | Sumber ragged hierarchy |
| `products` | `product_id` | `sku_code` (NK), `product_name`, `brand`, `category_id`, `unit_cost`, `unit_price`, `price_tier`, `launch_date`, `is_active`, `updated_at` | Mengalami perubahan SCD 1/2/3 di Day 2 |
| `stores` | `store_id` | `store_code` (NK), `store_name`, `store_type` (`POS`/`Warehouse`/`OnlineHub`), `city`, `region` (`Java`/`Sumatra`/`Kalimantan`/`Sulawesi`), `manager_name`, `open_date`, `updated_at` | Region dipakai untuk RLS Superset |
| `employees` | `employee_id` | `employee_code` (NK), `full_name`, `role_title`, `store_id`, `hire_date`, `is_active`, `updated_at` | Kasir / Buyer / Fulfillment Staff |
| `pos_transactions` | `transaction_id` | `transaction_number` (DD), `transaction_ts`, `store_id`, `customer_code`, `employee_id`, `channel_code`, `payment_method`, `delivery_type`, `is_gift_wrapped`, `receipt_type`, `updated_at`, `is_deleted` | Header transaksi POS & E-Com |
| `pos_transaction_items` | `transaction_item_id` | `transaction_id` (FK), `line_number`, `sku_code`, `promotion_code`, `quantity`, `unit_price`, `discount_amount`, `updated_at` | Grain line-item untuk `fact_retail_sales` |
| `ecom_orders` | `order_id` | `order_number`, `customer_code`, `channel_code`, `promotion_code`, `order_ts`, `paid_ts`, `packed_ts`, `shipped_ts`, `delivered_ts`, `returned_ts`, `order_status`, `updated_at` | Berubah status lintas Day 1 -> Day 2 -> Day 3 |
| `ecom_order_items` | `order_item_id` | `order_id` (FK), `sku_code`, `quantity`, `unit_price`, `discount_amount`, `updated_at` | Grain line-item untuk `fact_order_fulfillment` |
| `inventory_snapshots` | `(snapshot_date, store_id, product_id)` | `qty_on_hand`, `qty_reserved`, `unit_cost`, `reorder_point`, `updated_at` | Snapshot stok harian |
| `purchase_orders` | `po_id` | `po_number`, `vendor_code`, `warehouse_store_id`, `buyer_employee_id`, `po_date`, `expected_delivery_date`, `currency_code` (`IDR`/`USD`/`EUR`), `header_freight_amount`, `po_status`, `updated_at` | Header PO multi-mata uang + freight header |
| `purchase_order_items` | `po_item_id` | `po_id` (FK), `line_number`, `sku_code`, `ordered_qty`, `received_qty`, `unit_cost_local`, `updated_at` | Line-item PO untuk alokasi freight |

### 3.2 File Eksternal di `data/landing/<batch>/`

| File Pattern | Format | Isi & Skenario |
|---|---|---|
| `crm_customers_<batch>.csv` | CSV (UTF-8, `,`) | `customer_code`, `full_name`, `email`, `city`, `region`, `birth_year`, `age_band`, `income_tier`, `loyalty_tier`, `rfm_segment`, `segment_groups` (pipe-separated multivalued e.g. `VIP\|TECH_LOVER`), `registration_date`, `updated_at`. Day 3 berisi duplikat & email rusak! |
| `promotions_<batch>.csv` | CSV | `promotion_code`, `promotion_name`, `promo_type`, `discount_pct`, `start_date`, `end_date`, `eligible_skus`, `eligible_stores` (dipakai membangun `dim_promotion` dan factless `fact_promotion_coverage`). |
| `vendor_catalog_<batch>.json` | JSON Array | `vendor_code`, `vendor_name`, `country`, `payment_terms_days`, `preferred_currency`, `rating_tier`, `updated_at`. |
| `fx_rates_<batch>.json` | JSON Array | `rate_date`, `from_currency`, `to_currency` (`USD`), `exchange_rate`. |

---

### 3.3 Data Warehouse (`pg-dw` / database `novaretail_dw`) — 5-Schema Architecture

| Schema | Peran Kimball | Kebijakan Retensi & Akses |
|---|---|---|
| `stg` | **Back Room Staging Area** — cerminan mentah sumber per batch (`stg_*`), tanpa FK constraint | Truncate/overwrite per batch atau partisi batch; tidak diakses BI |
| `dq` | **Error Event & Quarantine Schema** — menyimpan baris ditolak & fakta pelanggaran DQ | Append-only; diakses oleh BI Operations Dashboard |
| `ods` | **Cleansed & Conformed Staging** — hasil lolos DQ screen, terdeduplikasi, dan terstandardisasi | Intermediate layer sebelum pemuatan dimensi/fakta |
| `dw` | **Front Room Presentation Area** — Star Schema (Dimensions, Bridges, Facts, Aggregates, & BI Views `v_*`) | Diakses oleh Apache Superset; wajib Referential Integrity penuh |
| `meta` | **ETL Metadata & Operations** — Watermarks, Batch Run, Step Logs, Reconciliation Logs | Diakses oleh Apache Hop & BI Operations Dashboard |

### 3.4 Kontrak Tabel Inti `dw.*`, `dq.*`, dan `meta.*`

#### Konvensi Wajib Seluruh Tabel `dw.*`
1. **Surrogate Key (`*_sk`)**: `INTEGER` / `BIGINT` (`GENERATED BY DEFAULT AS IDENTITY`), **bukan** natural key dari OLTP.
   - Exception: `dim_date.date_key` memakai smart integer `YYYYMMDD` (misal `20250115`) dengan `-1` untuk `Unknown` dan `-2` untuk `Not Applicable / Pending`.
   - Exception: `dim_time.time_key` memakai smart integer `HHMM` (`0000`–`2359`) dengan `-1` untuk `Unknown`.
2. **Default Unknown Members**: Setiap tabel dimensi WAJIB memiliki baris seed:
   - `sk = -1`: Natural Key `'UNKNOWN'`, Label `'Unknown'`
   - `sk = -2`: Natural Key `'N/A'`, Label `'Not Applicable'`
3. **Audit Traceability**: Setiap tabel dimensi dan fakta WAJIB memiliki kolom `audit_sk INTEGER NOT NULL REFERENCES dw.dim_audit(audit_sk)`.
4. **SCD Type 2 Standard Columns**:
   - `effective_from DATE NOT NULL`
   - `effective_to DATE NOT NULL DEFAULT DATE '9999-12-31'`
   - `is_current BOOLEAN NOT NULL DEFAULT TRUE`
   - `row_version INTEGER NOT NULL DEFAULT 1`
   - `row_hash VARCHAR(64)` (MD5/SHA256 atribut tracked)
   - `is_inferred BOOLEAN NOT NULL DEFAULT FALSE` (untuk Late-Arriving Dimensions di Modul 09)

#### Daftar Tabel `dw.*` (Presentation Area)
- **Dimensions**:
  - `dw.dim_audit` (`audit_sk`, `batch_run_id`, `pipeline_name`, `source_system`, `extracted_at`, `dq_pass_rate`, `rows_extracted`, `rows_rejected`, `status`)
  - `dw.dim_date` (`date_key`, `full_date`, `day_of_week`, `day_name`, `day_of_month`, `week_of_year`, `month_num`, `month_name`, `quarter_num`, `year_num`, `fiscal_year`, `fiscal_quarter`, `is_weekend`, `is_holiday`, `holiday_name`)
  - `dw.dim_time` (`time_key`, `hour_24`, `minute_of_hour`, `day_part`, `shift_name`)
  - `dw.dim_channel` (`channel_sk`, `channel_code`, `channel_name`, `channel_group`, `audit_sk`)
  - `dw.dim_store` (`store_sk`, `store_code`, `store_name`, `store_type`, `city`, `region`, `manager_name`, `open_date`, `audit_sk`)
  - `dw.dim_employee` (`employee_sk`, `employee_code`, `full_name`, `role_title`, `store_code`, `hire_date`, `is_active`, `audit_sk`)
  - `dw.dim_promotion` (`promotion_sk`, `promotion_code`, `promotion_name`, `promo_type`, `discount_pct`, `start_date`, `end_date`, `audit_sk`)
  - `dw.dim_vendor` (`vendor_sk`, `vendor_code`, `vendor_name`, `country`, `payment_terms_days`, `preferred_currency`, `rating_tier`, `audit_sk`)
  - `dw.dim_junk_sales` (`junk_sales_sk`, `payment_method`, `delivery_type`, `is_gift_wrapped`, `receipt_type`, `audit_sk`)
  - `dw.dim_currency_rate` (`currency_rate_sk`, `rate_date_key`, `from_currency`, `to_currency`, `exchange_rate`, `audit_sk`)
  - `dw.dim_product` (**SCD 0/1/2/3/6 + Inferred**: `product_sk`, `sku_code`, `product_name` [T1], `brand` [T2], `category_code` [T2], `category_name` [T2], `prior_category_name` [T3], `current_category_name` [T6], `price_tier` [T2], `launch_date` [T0], `effective_from`, `effective_to`, `is_current`, `row_version`, `row_hash`, `is_inferred`, `audit_sk`)
  - `dw.dim_customer_demographics` (**Mini-Dimension Type 4**: `demographics_sk`, `age_band`, `income_tier`, `loyalty_tier`, `rfm_segment`, `audit_sk`)
  - `dw.dim_customer` (**SCD 0/1/2 + Type 5 Current Outrigger + Inferred**: `customer_sk`, `customer_code`, `full_name` [T1], `email` [T1], `city` [T2], `region` [T2], `registration_date` [T0], `current_demographics_sk` [T5 FK], `effective_from`, `effective_to`, `is_current`, `row_version`, `row_hash`, `is_inferred`, `audit_sk`)
  - `dw.dim_category_node` & `dw.bridge_product_category_hierarchy` (`ancestor_category_sk`, `descendant_category_sk`, `depth_from_parent`, `is_bottom_leaf`)
  - `dw.dim_customer_group` & `dw.bridge_customer_group` (`customer_sk`, `group_sk`, `weight_factor`)
- **Facts**:
  - `dw.fact_retail_sales` *(Transaction Fact; di Modul 10 dikonversi ke Declarative Range Partitioned by `date_key`)*: `sales_fact_id`, `date_key`, `time_key`, `product_sk`, `store_sk`, `customer_sk`, `demographics_sk`, `promotion_sk`, `channel_sk`, `employee_sk`, `junk_sales_sk`, `audit_sk`, `transaction_number` (DD), `line_number`, `quantity`, `unit_price`, `unit_cost`, `gross_sales_amount`, `discount_amount`, `net_sales_amount`, `cost_amount`, `gross_profit_amount`, `is_reversal`
  - `dw.fact_promotion_coverage` *(Factless Fact)*: `date_key`, `product_sk`, `store_sk`, `promotion_sk`, `audit_sk`
  - `dw.fact_inventory_daily_snapshot` *(Periodic Snapshot Fact)*: `date_key`, `product_sk`, `store_sk`, `vendor_sk`, `audit_sk`, `qty_on_hand`, `qty_reserved`, `qty_available`, `inventory_value_amount`, `is_stockout`
  - `dw.fact_order_fulfillment` *(Accumulating Snapshot Fact)*: `order_number`, `order_line_number`, `order_date_key`, `paid_date_key`, `packed_date_key`, `shipped_date_key`, `delivered_date_key`, `returned_date_key`, `product_sk`, `customer_sk`, `demographics_sk`, `promotion_sk`, `channel_sk`, `audit_sk`, `order_status`, `quantity`, `net_order_amount`, `order_to_paid_days`, `paid_to_ship_days`, `ship_to_delivery_days`, `total_fulfillment_days`, `is_returned`
  - `dw.fact_procurement_po` *(Transaction Fact + Multi-Currency + Freight Allocation)*: `po_number`, `po_line_number`, `po_date_key`, `expected_delivery_date_key`, `product_sk`, `store_sk`, `vendor_sk`, `employee_sk`, `currency_rate_sk`, `audit_sk`, `currency_code`, `ordered_qty`, `received_qty`, `unit_cost_local`, `po_amount_local`, `allocated_freight_local`, `total_landed_cost_local`, `total_landed_cost_usd`
- **Shrunken Dimensions & Aggregates (Modul 10)**:
  - `dw.dim_month`, `dw.dim_product_category`
  - `dw.agg_sales_monthly_category`, `dw.agg_inventory_weekly_warehouse`
- **Role-Playing & BI Semantic Views**:
  - `dw.v_dim_order_date`, `dw.v_dim_paid_date`, `dw.v_dim_packed_date`, `dw.v_dim_shipped_date`, `dw.v_dim_delivered_date`, `dw.v_dim_po_date`
  - `dw.v_bi_retail_sales`, `dw.v_bi_inventory_daily`, `dw.v_bi_order_fulfillment`, `dw.v_bi_procurement_po`, `dw.v_bi_drill_across_store_monthly`

#### Daftar Tabel `dq.*` dan `meta.*`
- `dq.dim_dq_rule` (`dq_rule_sk`, `rule_code`, `rule_name`, `rule_tier` [`COLUMN`/`STRUCTURE`/`BUSINESS`], `severity` [`FATAL`/`WARNING`], `target_entity`)
- `dq.fact_dq_error_event` (`error_event_id`, `date_key`, `time_key`, `audit_sk`, `dq_rule_sk`, `source_table`, `natural_key_ref`, `error_detail`, `detected_at`)
- `dq.quarantine_pos_sales`, `dq.quarantine_customers` (menyimpan payload mentah + `error_reason` + `audit_sk`)
- `meta.etl_watermark` (`source_name` PK, `last_watermark_ts`, `last_batch_name`, `updated_at`)
- `meta.etl_batch_run` (`batch_run_id` PK, `batch_name`, `started_at`, `ended_at`, `status`, `error_message`)
- `meta.etl_step_log` (`step_log_id` PK, `batch_run_id`, `pipeline_name`, `started_at`, `ended_at`, `rows_read`, `rows_written`, `rows_rejected`, `status`)
- `meta.etl_reconciliation_log` (`recon_id` PK, `batch_run_id`, `check_name`, `source_value`, `target_value`, `variance`, `is_passed`, `checked_at`)

---

## 4. Kontrak Simulator Data Multi-Hari (`scripts/data_generator.py`)

Generator bersifat **100% deterministik (`seed = 42`)** dan dijalankan lewat CLI:
```bash
python scripts/data_generator.py --batch day1 --scale default
python scripts/data_generator.py --batch day2 --scale default
python scripts/data_generator.py --batch day3 --scale default
python scripts/data_generator.py --batch day3b --scale default
python scripts/data_generator.py --batch perf_large --scale large
```

| Batch | Simulasi Tanggal Bisnis | Perubahan & Skenario Wajib yang Diinjeksikan |
|---|---|---|
| `day1` | 90 hari historis (`2025-01-01` s.d. `2025-03-31`) | Initial load: 12 toko (4 region), 150 produk (pohon kategori ragged 2–4 level), 500 pelanggan + demografi & multi-grup, 20 vendor, 15 promo, ~25.000 baris POS/E-Com sales, ~10.000 baris inventory snapshot, ~1.500 ecom orders (sebagian baru `ORDERED`/`PAID`/`PACKED`), ~600 PO multi-currency (IDR/USD/EUR). |
| `day2` | `2025-04-01` | Incremental harian + **SCD Changes**: 5 produk berubah kategori/price_tier (T2/T3/T6), 3 produk koreksi typo nama (T1), 10 pelanggan pindah kota (T2) + 25 pelanggan naik loyalty/income tier (Mini-Dim T4/T5), 200 order Day 1 bergerak status ke `SHIPPED`/`DELIVERED`, 2 transaksi POS ditandai `is_deleted = true`. |
| `day3` | `2025-04-02` | **Dirty Data Anomalies**: 15 baris POS dengan `sku_code IS NULL` / `unit_price <= 0` / `store_id = 9999` (orphan), 10 baris CRM duplikat `customer_code` & email invalid. **Late-Arriving**: 3 transaksi POS dengan `sku_code` baru (`SKU-LATE-001..003`) & 2 `customer_code` baru (`CUST-LATE-001..002`) yang belum ada di master; 5 **Late-Arriving Facts** bertanggal `2025-03-15` (sebelum perubahan kategori Day 2!) untuk produk yang sudah berubah kategori; 1 transaksi koreksi/reversal. |
| `day3b` | `2025-04-02` (master backfill) | Kedatangan master resmi untuk `SKU-LATE-001..003` dan `CUST-LATE-001..002` untuk menguji backfill *Inferred Member* tanpa mengubah Surrogate Key. |
| `perf_large` | 12 bulan (`2025-01-01` s.d. `2025-12-31`) | ~1.000.000 baris `fact_retail_sales` langsung ke staging/DW khusus untuk benchmark Partitioning, BRIN/B-Tree Indexing, Bulk Loader, dan Aggregate Tables di Modul 10. |

---

## 5. Standar Apache Hop & Apache Superset

### 5.1 Standar Apache Hop (Wajib Dipatuhi AI Agent & Peserta)
Setiap AI agent yang membuat `.hpl` atau `.hwf` **WAJIB membaca skill `apache-hop-development`** dan menegakkan seluruh aturan di `STANDARDS.md`:
1. **Batas Kompleksitas**: Maksimal `< 20` transforms per `.hpl` dan `< 15` actions per `.hwf` (pecah menjadi sub-pipeline / sub-workflow modular).
2. **Layout 2D**: S-Curve / U-Curve, jarak grid `150px`, snap-to-grid kelipatan `50px`.
3. **Mandatory `<notepads>`**: Blok `#Story`, `#HowToTest`, `#Author` di `yloc = 0`.
4. **Native Transforms First**: Utamakan transform native (`Filter Rows`, `Data Validator`, `Stream Lookup`, `Add a checksum`, `Dimension Lookup / Update`, `PostgreSQL Bulk Loader`, `Select Values`) dibandingkan JavaScript/User Defined Java Class.
5. **Parameterisasi**: Selalu gunakan `${PROJECT_HOME}`, `${BATCH_NAME}`, `${LANDING_DIR}` — dilarang keras hardcode path absolut lokal.
6. **Workflow Startup Logging**: Setiap `.hwf` diawali `START` -> `WRITE_TO_LOG` untuk mencatat parameter masuk.
7. **Konvensi Penamaan**:
   - Pipeline: `pl_<layer>_<entity>.hpl` (contoh: `pl_stg_extract_pos.hpl`, `pl_dw_dim_product_scd.hpl`, `pl_dw_fact_retail_sales.hpl`)
   - Workflow: `wf_<scope>.hwf` (contoh: `wf_extract_all.hwf`, `wf_master_daily_dw.hwf`)
   - Eksekusi headless CLI:
     ```bash
     docker compose -f infra/docker-compose.yml run --rm hop-cli \
       hop-run.sh -j novaretail -e dev -r local -f /files/project/solution/m02/wf_extract_all.hwf -p BATCH_NAME=day1
     ```

### 5.2 Standar Apache Superset
- Koneksi database default di Superset: **`NovaRetail DW (PostgreSQL)`** mengarah ke `postgresql+psycopg2://dw_user:dw_pass@pg-dw:5432/novaretail_dw`.
- Koneksi otomatis didaftarkan saat bootstrap Phase 00 (via `superset set-database-uri` / Python init script).
- Setiap modul yang memiliki Mini-Lab Superset menyediakan:
  - Panduan langkah UI eksplisit di `LAB.md` (Dataset -> Metrics -> Chart -> Dashboard)
  - File asset export `.zip` di `modules/<mod>/solution/` yang bisa di-import via `superset import-dashboards` atau UI Superset.

---

## 6. Framework Checkpoint Reset & Auto-Verifier

### 6.1 Checkpoint Reset (`scripts/checkpoint.py`)
Agar peserta dapat mengulang modul mana pun atau melompat ke modul tertentu tanpa state rusak:
```bash
python scripts/checkpoint.py --prepare m05
```
Cara kerjanya:
1. Membersihkan database `pg-dw` & `pg-oltp` ke keadaan bersih.
2. Memuat data OLTP & landing files yang dibutuhkan sebagai prasyarat modul `m05`.
3. Menjalankan DDL & reference `solution/` untuk modul `m01` s.d. `m04` secara berurutan lewat `psql` + `hop-cli`.
4. Memastikan peserta langsung berada di titik awal eksak Modul 05!

### 6.2 Auto-Verifier (`modules/mXX_.../verify.py`)
Setiap modul memiliki skrip verifikasi mandiri:
```bash
# Verifikasi pekerjaan peserta di workspace
python modules/m05_scd_patterns/verify.py --mode workspace

# Verifikasi reference solution (dipakai AI agent saat development & CI)
python modules/m05_scd_patterns/verify.py --mode solution
```
Output berupa checklist berwarna `[PASS]` / `[FAIL]` per kriteria bisnis & teknis (jumlah baris, integritas FK, aturan SCD Type 2 non-overlap, akurasi total rupiah tie-out, exit code Hop CLI = 0, keberadaan metadata audit, serta eksistensi aset Superset via REST API/CLI bila relevan), dan exit code `0` hanya jika **100% kriteria lulus**.
