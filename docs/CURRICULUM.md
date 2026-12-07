# Kurikulum Enterprise Open-Source Data Warehouse (Kimball Methodology)

> **Stack**: Apache Hop (ETL/Orchestration) + PostgreSQL 16 (OLTP & Data Warehouse) + Apache Superset (Enterprise BI) — 100% Open Source, berjalan penuh via Docker Compose.
>
> **Referensi Utama (di folder `resource/`)**:
> - **[DW-TK]** Ralph Kimball & Margy Ross, *The Data Warehouse Toolkit, 3rd Edition: The Definitive Guide to Dimensional Modeling* (Wiley, 2013)
> - **[ETL-TK]** Ralph Kimball & Joe Caserta, *The Data Warehouse ETL Toolkit: Practical Techniques for Extracting, Cleaning, Conforming, and Delivering Data* (Wiley, 2004)

---

## 1. Profil Course & Pendekatan Belajar

- **Target Peserta**: Data Engineer / BI Developer / Data Analyst yang sudah familiar dengan SQL & konsep database, namun ingin menguasai **Kimball Dimensional Modeling**, **34 Subsystems ETL Architecture**, **Apache Hop**, **PostgreSQL DW Engineering**, dan **Apache Superset** secara *enterprise-grade*.
- **Filosofi Learning by Doing**:
  - Setiap modul dibangun di atas satu studi kasus perusahaan enterprise terpadu: **NovaRetail Enterprise** (*Omnichannel Retail & Supply Chain*).
  - Setiap modul memiliki: ringkasan teori terpetakan ke bab eksak `[DW-TK]` dan `[ETL-TK]`, panduan lab *step-by-step* (*build-from-scratch*) dengan konfigurasi eksplisit tiap transform Apache Hop dan chart Superset, **auto-verifier script** (pass/fail per kriteria), folder `solution/` terverifikasi, serta **checkpoint reset script** agar modul mana pun dapat diulang atau dimasuki secara bersih.
- **Bahasa**: Penjelasan dalam Bahasa Indonesia natural dengan istilah teknis DW/Kimball berbahasa Inggris (*Surrogate Key, Conformed Dimension, Grain, SCD Type 2, Staging Area*); seluruh objek teknis (tabel, kolom, file, kode) berbahasa Inggris standar industri.

---

## 2. Studi Kasus Terpadu: NovaRetail Enterprise & Kimball Bus Matrix

**NovaRetail Enterprise** adalah perusahaan ritel omnichannel dengan 5 proses bisnis utama yang saling berbagi **Conformed Dimensions** (memungkinkan *Drill-Across Analytics* di Apache Superset):

1. **Retail POS & E-Commerce Sales** — transaksi penjualan line-item dari toko fisik (POS) dan aplikasi e-commerce.
2. **Promotion Coverage** — cakupan produk yang sedang masuk kampanye promosi per toko per hari (analisis produk promo yang *tidak* terjual).
3. **Inventory Management** — snapshot saldo stok harian di gudang dan toko (pengukuran *semi-additive*).
4. **Order Management & Fulfillment** — siklus pemenuhan pesanan e-commerce (*Ordered -> Paid -> Packed -> Shipped -> Delivered -> Returned*).
5. **Procurement & Supply Chain** — Purchase Order (PO) ke pemasok lintas mata uang (IDR, USD, EUR) dengan alokasi biaya kirim tingkat header ke line-item.
6. **ETL Data Quality & Operations** — pencatatan pelanggaran aturan kualitas data (*Error Event Schema*) dan metadata eksekusi ETL (*Audit Dimension*).

### Enterprise Data Warehouse Bus Matrix

| Business Process (Fact Table) | Fact Type | `dim_date` | `dim_time` | `dim_product` | `dim_store` | `dim_customer` | `dim_customer_demographics` | `dim_promotion` | `dim_channel` | `dim_vendor` | `dim_employee` | `dim_junk_sales` | `dim_audit` |
|---|---|:---:|:---:|:---:|:---:|:---:|:---:|:---:|:---:|:---:|:---:|:---:|:---:|
| **Retail Sales** (`fact_retail_sales`) | Transaction | X | X | X | X | X | X | X | X | | X | X | X |
| **Promotion Coverage** (`fact_promotion_coverage`) | Factless | X | | X | X | | | X | | | | | X |
| **Daily Inventory** (`fact_inventory_daily_snapshot`) | Periodic Snapshot | X | | X | X | | | | | X | | | X |
| **Order Fulfillment** (`fact_order_fulfillment`) | Accumulating Snapshot | X (x5 Role-Playing) | | X | | X | X | X | X | | X | | X |
| **Procurement PO** (`fact_procurement_po`) | Transaction | X (x2 Role-Playing) | | X | X | | | | | X | X | | X |
| **DQ Error Events** (`dq.fact_dq_error_event`) | Event / Audit | X | X | | | | | | | | | | X |

---

## 3. Peta Kurikulum (Phase 00 + 12 Modul Hands-On)

### Phase 00 — Platform Bootstrap & Multi-Day Data Simulator *(Infra Prerequisite)*
- **Tujuan**: Menyiapkan stack Docker Compose lengkap (`pg-oltp`, `pg-dw`, `hop-web`, `hop-cli`, `superset`) dan generator data Python deterministik lintas hari (*Day 1 Initial Historical*, *Day 2 Incremental + SCD + Order Transitions*, *Day 3 Dirty Data + Late-Arriving + Duplicate Replay*, plus mode `--scale large` ~1 juta baris).
- **Output Praktis**: Semua container sehat, database OLTP terisi batch Day 1, file CSV/JSON drop tersedia, framework checkpoint & auto-verifier siap pakai.

---

### Modul 01 — Arsitektur Kimball, Enterprise Bus Matrix & Source Data Profiling
- **Referensi Buku**:
  - `[DW-TK]` Ch. 1 (*DW/BI & Dimensional Modeling Primer*), Ch. 2 (*Kimball Techniques Overview*), Ch. 17 (*Lifecycle Overview*), Ch. 18 (*Dimensional Modeling Process*)
  - `[ETL-TK]` Ch. 1 (*Surrounding the Requirements: Back Room vs Front Room*), Ch. 2 (*ETL Data Structures*), Ch. 3 Part 1 (*Logical Data Map & Data Profiling*)
- **Subsystems ETL**: Subsystem 1 (*Data Profiling*)
- **Kompetensi & Hands-On**:
  - Membedakan 3NF OLTP (`pg-oltp`) vs 5-Schema DW (`stg`, `ods`, `dw`, `dq`, `meta`) di `pg-dw`.
  - Melakukan *Data Profiling* pada tabel OLTP dan flat files (null rate, cardinality, orphan foreign keys, format inkonsisten) lewat SQL & pipeline profiling pertama di Apache Hop Web.
  - Setup proyek Apache Hop (`novaretail`), Environment `dev`, Metadata JDBC (`oltp_db`, `dw_db`), dan memverifikasi koneksi `pg-dw` di Apache Superset SQL Lab.
- **Estimasi Waktu**: 2–3 jam.

---

### Modul 02 — Staging Area, Multi-Source Extraction & Incremental Watermark
- **Referensi Buku**:
  - `[ETL-TK]` Ch. 2 (*To Stage or Not to Stage, Designing the Staging Area*), Ch. 3 Part 2–3 (*Extracting Relational, Flat Files, Changed Data, Detecting Deletes*)
  - `[DW-TK]` Ch. 19 (*Subsystems 1–3: Profiling, CDC, Extract System*)
- **Subsystems ETL**: Subsystems 2–3 (*Change Data Capture & Extract System*)
- **Kompetensi & Hands-On**:
  - Merancang skema `stg.*` dan tabel kendali watermark `meta.etl_watermark`.
  - Membangun pipeline ekstraksi multi-sumber di Apache Hop:
    1. Relational Incremental Extract dari `pg-oltp` berbasis `updated_at` watermark (POS Sales, Orders, Inventory, POs).
    2. Flat File CSV Extract (`crm_customers_*.csv`, `promotions_*.csv`).
    3. Semi-Structured JSON Extract (`vendor_catalog_*.json`, `fx_rates_*.json`).
    4. Soft-delete & deletion detection pattern.
  - Merangkai sub-workflow `wf_extract_all.hwf` dan menguji batch Day 1 -> Day 2 secara idempoten.
- **Estimasi Waktu**: 3–4 jam.

---

### Modul 03 — Data Quality Screens, Quarantine & Audit Dimension
- **Referensi Buku**:
  - `[ETL-TK]` Ch. 4 (*Cleaning and Conforming: Error Event Table, Audit Dimension, Column/Structure/Business Rule Screens, Matching/Deduplication & Surviving*)
  - `[DW-TK]` Ch. 19 (*Subsystems 4–8: Data Cleaning, Error Event Schema, Audit Dimension, Deduplicating, Conforming*)
- **Subsystems ETL**: Subsystems 4–8 (*Cleaning & Conforming*)
- **Kompetensi & Hands-On**:
  - Memicu batch **Day 3 Dirty Data** (SKU null, harga negatif, `store_id` yatim/orphan, email pelanggan duplikat, tanggal transaksi di masa depan).
  - Membangun **3-Tier Data Quality Gatekeeper** di Apache Hop menggunakan native transforms (`Data Validator`, `Filter Rows`, `Unique Rows`, `Stream Lookup`, error-handling hops):
    - *Fatal/Reject* -> dikarantina ke `dq.quarantine_*` & dicatat ke `dq.fact_dq_error_event`.
    - *Warning/Cleanse* -> distandardisasi (trim, uppercase kode, default value) lalu diteruskan ke `ods.*`.
  - Membuat & mengisi `dw.dim_audit` per batch/pipeline sehingga setiap baris fact & dimension dapat ditelusuri asal-usul dan skor kualitasnya (*Lineage*).
  - **Mini-Lab Superset #1**: Membuat 2 chart pertama — *DQ Error Count by Rule Severity* dan *Pass vs Quarantine Rate by Source*.
- **Estimasi Waktu**: 3–4 jam.

---

### Modul 04 — Core Dimensions, Surrogate Keys, Calendar, Role-Playing & Junk Dimensions
- **Referensi Buku**:
  - `[DW-TK]` Ch. 2 (*Dimension Table Techniques*), Ch. 3 (*Retail Sales Dimensions*)
  - `[ETL-TK]` Ch. 5 (*Basic Structure of a Dimension, Date/Time Dimensions, Surrogate Keys, Junk & Role-Playing*)
  - `[DW-TK]` Ch. 19 (*Subsystems 9–10, 13–14*)
- **Subsystems ETL**: Subsystems 10 (*Surrogate Key Generator*), 13 (*Dimension Manager*), 14 (*Fact Provider prep*)
- **Kompetensi & Hands-On**:
  - Menerapkan aturan *Surrogate Key* enterprise (integer key independen dari OLTP + seeded Unknown/Not-Applicable members `sk = -1` dan `-2`).
  - Membangun `dw.dim_date` (smart key `YYYYMMDD`, tahun fiskal, kuartal, hari libur nasional, flag weekend) dan `dw.dim_time` (per menit/jam + shift operasional) langsung via Apache Hop (`Generate Rows` + `Calculator`).
  - Membangun **Role-Playing Dimension Views** (`v_dim_order_date`, `v_dim_paid_date`, `v_dim_ship_date`, `v_dim_delivery_date`).
  - Membangun **Junk Dimension** (`dw.dim_junk_sales`: kombinasi `payment_method`, `delivery_type`, `is_gift_wrapped`, `receipt_type`) serta dimensi conformed `dw.dim_store`, `dw.dim_promotion`, `dw.dim_channel`, `dw.dim_vendor`, `dw.dim_employee`.
- **Estimasi Waktu**: 3–4 jam.

---

### Modul 05 — Slowly Changing Dimensions (SCD Types 0, 1, 2, 3, 4/Mini-Dim, 5 & 6)
- **Referensi Buku**:
  - `[DW-TK]` Ch. 5 (*Procurement — Complete SCD Types 0 through 7*), Ch. 8 (*CRM — Mini-Dimensions & Outriggers*)
  - `[ETL-TK]` Ch. 5 (*Implementing SCD 1/2/3, Big Dimensions, Hash Change Detection*)
  - `[DW-TK]` Ch. 19 (*Subsystem 9: Slowly Changing Dimension Manager*)
- **Subsystems ETL**: Subsystem 9 (*SCD Manager*)
- **Kompetensi & Hands-On**:
  - Memahami kapan memilih tiap tipe SCD berdasarkan kebutuhan bisnis:
    - **Type 0**: `first_registration_date`, `original_sku_launch_date` (immutable).
    - **Type 1**: koreksi typo nama produk / alamat email.
    - **Type 2**: perpindahan kategori produk, perubahan tier harga, perubahan domisili/segmen pelanggan (`effective_from`, `effective_to`, `is_current`, `row_version`).
    - **Type 3**: kolom `prior_category` pada `dim_product` untuk perbandingan cepat "sebelum vs sesudah reorganisasi kategori".
    - **Type 4 (Mini-Dimension) + Type 5 (Current Outrigger)**: memisahkan atribut demografi cepat berubah (`age_band`, `income_tier`, `loyalty_tier`, `rfm_segment`) ke `dw.dim_customer_demographics` agar `dim_customer` tidak meledak ukurannya, plus menyimpan `current_demographics_sk` di `dim_customer`.
    - **Type 6 (Hybrid 1+2+3)**: atribut `current_category` yang selalu di-overwrite di semua baris historis SCD2 `dim_product` agar user bisa memfilter pakai kategori historis MAUPUN kategori terkini!
  - Membangun 2 pendekatan di Apache Hop:
    1. Built-in `Dimension Lookup / Update` untuk `dim_product`.
    2. Enterprise **MD5 Hash-Diff Pipeline** (`Add a checksum` + `Merge Rows (diff)` + `Synchronize after merge`) untuk `dim_customer` + `dim_customer_demographics`.
  - Menjalankan transisi Day 1 -> Day 2 dan memverifikasi integritas rentang tanggal efektif tanpa gap/overlap.
- **Estimasi Waktu**: 4–5 jam.

---

### Modul 06 — Advanced Dimensions: Ragged Hierarchies & Multivalued Bridge Tables
- **Referensi Buku**:
  - `[DW-TK]` Ch. 8 (*CRM — Multivalued Dimensions, Customer Behavior Study Groups, Ragged/Variable-Depth Hierarchies*), Ch. 9 (*HR — Org Hierarchy Bridge*)
  - `[ETL-TK]` Ch. 5 (*Hierarchies & Bridge Tables*)
  - `[DW-TK]` Ch. 19 (*Subsystem 11: Hierarchy Manager*)
- **Subsystems ETL**: Subsystem 11 (*Hierarchy Manager*)
- **Kompetensi & Hands-On**:
  - Menyelesaikan masalah *variable-depth hierarchy* pada pohon kategori produk (`Root -> Department -> Category -> Subcategory -> Micro-Category` yang kedalamannya berbeda-beda) menggunakan **Hierarchy Bridge / Closure Table** (`dw.bridge_product_category_hierarchy`: `ancestor_sk`, `descendant_sk`, `depth_from_parent`, `is_bottom_leaf`).
  - Menyelesaikan hubungan *many-to-many* antara pelanggan dan multi-grup minat/segmen (`dw.bridge_customer_group`) menggunakan **Weighting Factor** (`SUM(weight_factor) = 1.0`) guna mencegah *double counting* vs *Impact Report* tanpa bobot.
  - Membangun pipeline Apache Hop + PostgreSQL Recursive CTE untuk mematerialisasi kedua bridge table.
  - **Mini-Lab Superset #2**: Visualisasi *Category Tree Roll-up* & perbandingan *Weighted vs Unweighted Segment Revenue*.
- **Estimasi Waktu**: 3 jam.

---

### Modul 07 — Transaction Fact Tables, Surrogate Key Pipeline & Factless Facts
- **Referensi Buku**:
  - `[DW-TK]` Ch. 3 (*Retail Sales: Transaction Fact, Degenerate Dimension, Additive vs Non-Additive Facts, Factless Promotion Coverage*)
  - `[ETL-TK]` Ch. 6 (*Basic Fact Structure, Referential Integrity, Surrogate Key Pipeline, Factless Fact Tables*)
  - `[DW-TK]` Ch. 19 (*Subsystems 15–16*)
- **Subsystems ETL**: Subsystems 15 (*Fact Table Builders*), 16 (*Surrogate Key Pipeline*)
- **Kompetensi & Hands-On**:
  - Mendeklarasikan grain eksak `dw.fact_retail_sales`: *1 baris per item produk per struk transaksi POS/E-Commerce*.
  - Membangun **Surrogate Key Pipeline** di Apache Hop: lookup ke seluruh dimensi conformed (`dim_date`, `dim_time`, `dim_product` SCD2 point-in-time, `dim_store`, `dim_customer`, `dim_customer_demographics`, `dim_promotion`, `dim_channel`, `dim_employee`, `dim_junk_sales`, `dim_audit`), dengan fallback aman ke Unknown Key (`-1`) atau karantina sesuai kebijakan RI.
  - Menyimpan Degenerate Dimension (`transaction_number`) dan memisahkan metrik Additive (`quantity`, `gross_sales_amount`, `discount_amount`, `net_sales_amount`, `cost_amount`, `gross_profit_amount`) dari Non-Additive (`unit_price`, `unit_cost`).
  - Membangun **Factless Fact Table** `dw.fact_promotion_coverage` untuk menjawab pertanyaan bisnis klasik Kimball: *"Produk promo mana saja yang TIDAK laku terjual selama periode promo?"*.
  - **Mini-Lab Superset #3**: Dashboard mini *Omnichannel Daily Sales & Promo Effectiveness* (termasuk tabel *Zero-Sales Promoted Products*).
- **Estimasi Waktu**: 4 jam.

---

### Modul 08 — Periodic Snapshot, Accumulating Snapshot & Multi-Currency Allocation
- **Referensi Buku**:
  - `[DW-TK]` Ch. 4 (*Inventory — Periodic Snapshot & Semi-Additive Measures*), Ch. 5 (*Procurement*), Ch. 6 (*Order Management — Accumulating Snapshot, Role-Playing Dates, Multi-Currency, Header-to-Line Allocation*)
  - `[ETL-TK]` Ch. 6 (*Periodic Snapshot, Accumulating Snapshot, Multi-Currency, Multiple UOM*)
- **Subsystems ETL**: Subsystems 15, 17, 18 (*Fact Builders & Multi-Fact Patterns*)
- **Kompetensi & Hands-On**:
  - **Periodic Snapshot Fact** (`dw.fact_inventory_daily_snapshot`): memuat saldo stok akhir hari per produk & toko/gudang. Mempraktikkan aturan **Semi-Additive Measure** (menjumlahkan lintas produk/toko, tetapi merata-rata atau mengambil akhir periode lintas waktu!).
  - **Accumulating Snapshot Fact** (`dw.fact_order_fulfillment`): 1 baris per order line yang **di-update** lintas batch (Day 1 *Ordered/Paid* -> Day 2 *Packed/Shipped* -> Day 3 *Delivered/Returned*) dengan 5 Role-Playing Date Keys (`order_date_key`, `paid_date_key`, `packed_date_key`, `shipped_date_key`, `delivered_date_key`, default `-1` bila belum terjadi) dan metrik lag otomatis (`order_to_ship_days`, `ship_to_delivery_days`, `total_fulfillment_days`).
  - **Multi-Currency & Header Allocation Fact** (`dw.fact_procurement_po`): mengonversi PO lintas mata uang (IDR/USD/EUR) memakai `dw.dim_currency_rate` ke `po_amount_local` dan `po_amount_usd`, sekaligus mengalokasikan biaya ongkir tingkat header PO secara proporsional ke tiap line-item.
  - **Mini-Lab Superset #4**: Chart *Inventory Days-of-Supply (Drill-Across Sales + Inventory)* dan *E-Commerce Order Fulfillment SLA Funnel*.
- **Estimasi Waktu**: 4–5 jam.

---

### Modul 09 — Late-Arriving Dimensions, Late-Arriving Facts & Fact Corrections
- **Referensi Buku**:
  - `[ETL-TK]` Ch. 5 (*Late-Arriving Dimensions*), Ch. 6 (*Late-Arriving Facts, Updating/Negating/Correcting Facts*)
  - `[DW-TK]` Ch. 19 (*Subsystems 19–20: Late-Arriving Data Handler*)
- **Subsystems ETL**: Subsystems 19–20 (*Late-Arriving Data*)
- **Kompetensi & Hands-On**:
  - **Skenario 1 — Late-Arriving Dimension (Inferred Member)**: Di Day 3, transaksi penjualan datang dengan `product_code` & `customer_code` baru yang belum ada di master feed. Pipeline Hop membuat *inferred placeholder row* (`is_inferred = true`, deskripsi `'Inferred - Pending Master'`) agar fact tetap termuat tanpa melanggar Referential Integrity; ketika data master tiba di batch koreksi (`Day 3b`), pipeline melakukan Type 1 *in-place backfill* pada placeholder tersebut tanpa mengubah surrogate key!
  - **Skenario 2 — Late-Arriving Fact**: Transaksi POS offline dari cabang terpencil baru tiba di Day 3 padahal terjadi di Day 1 (sebelum produk berpindah kategori di Day 2). Pipeline Hop wajib melakukan **historical range lookup** (`event_date BETWEEN effective_from AND effective_to`) agar terhubung ke versi SCD Type 2 yang benar saat kejadian!
  - **Skenario 3 — Fact Correction (Negating vs Overwrite)**: Mempraktikkan pola *Reversing/Negating Row* untuk akuntansi audit-trail pada `fact_retail_sales` (tidak pernah `DELETE` diam-diam!).
- **Estimasi Waktu**: 3–4 jam.

---

### Modul 10 — PostgreSQL DW Performance Engineering: Partitioning, Indexing & Aggregate Tables
- **Referensi Buku**:
  - `[ETL-TK]` Ch. 6 (*Managing Indexes, Managing Partitions, Aggregations & Design Requirements*), Ch. 7 (*Bulk Loaders, Sorting, Avoiding Triggers/Scalar Functions, DB Overhead*)
  - `[DW-TK]` Ch. 19 (*Subsystem 17: Aggregate Builder, Subsystem 21: OLAP/Query Acceleration*)
- **Subsystems ETL**: Subsystems 17 (*Aggregate Builder*), 21 (*OLAP/Acceleration*), plus Ch. 7 Physical Optimization
- **Kompetensi & Hands-On**:
  - Menjalankan generator data mode `--scale large` (~1.000.000 baris `fact_retail_sales`) untuk simulasi beban enterprise nyata.
  - Benchmark *before vs after* menggunakan `EXPLAIN (ANALYZE, BUFFERS)`:
    1. **Declarative Range Partitioning** bulanan berdasarkan `date_key` di PostgreSQL 16 (termasuk *Partition Pruning*!).
    2. **Indexing Strategy untuk Star Schema**: Composite B-Tree pada FK selektif vs **BRIN Index** pada kolom terurut waktu (`date_key`, `audit_key`).
    3. **PostgreSQL Bulk Loader (`COPY`)** di Apache Hop vs standard `Table Output` (mengukur perbedaan throughput rows/sec!).
    4. **Shrunken Conformed Dimensions & Aggregate Fact Tables**: membangun `dw.dim_month`, `dw.dim_product_category`, `dw.agg_sales_monthly_category`, dan `dw.agg_inventory_weekly_warehouse` melalui pipeline `pl_build_aggregates.hpl` + verifikasi konsistensi total 100% terhadap tabel atomik (*tie-out check*).
  - **Mini-Lab Superset #5**: Membandingkan waktu respon query dashboard atomik vs aggregate table.
- **Estimasi Waktu**: 4 jam.

---

### Modul 11 — Enterprise Orchestration, Metadata, Idempotency & Production Operations
- **Referensi Buku**:
  - `[ETL-TK]` Ch. 8 (*Operations: Scheduling, Dependencies, Restartability, Performance KPIs, Security, Archiving*), Ch. 9 (*Metadata: Process Execution, Batch, Error Event, Lineage*)
  - `[DW-TK]` Ch. 19 (*Subsystems 22–34: Job Scheduler, Backup, Recovery/Restart, Version Control, Workflow Monitor, Lineage*), Ch. 20 (*ETL Process & Tasks*)
- **Subsystems ETL**: Subsystems 22–34 (*Managing the ETL Environment*)
- **Kompetensi & Hands-On**:
  - Membangun tabel metadata operasional `meta.etl_batch_run`, `meta.etl_step_log`, dan `meta.etl_reconciliation_log`.
  - Merangkai **Master Enterprise DAG Workflow** (`wf_master_daily_dw.hwf`) dengan sub-workflow modular (<15 action per file sesuai standar Apache Hop):
    `Init Batch -> Extract -> DQ & ODS -> Conformed Dims -> SCD & Bridges -> Facts -> Aggregates -> Row-Count & Financial Tie-Out Reconciliation -> Close Batch`.
  - **Idempotency & Restartability Drill**:
    1. Menjalankan batch Day 2 **dua kali berturut-turut** -> membuktikan jumlah baris dan nilai rupiah di seluruh tabel `dw.*` 100% identik (nol duplikasi!).
    2. Simulasi kegagalan di tengah fase Fact -> memperbaiki penyebab -> restart workflow dari checkpoint tanpa merusak data.
  - Otomatisasi eksekusi harian via containerized cron / CLI script (`hop-run.sh`) dan ekspor dokumentasi *Data Lineage*.
- **Estimasi Waktu**: 4 jam.

---

### Modul 12 — Enterprise BI & Analytics dengan Apache Superset (Front Room Mastery)
- **Referensi Buku**:
  - `[DW-TK]` Ch. 1 (*The Publishing Metaphor & Front Room*), Ch. 17 (*BI Application Design & Lifecycle*), Ch. 3–6 (*Drill-Across Analytics*)
  - `[ETL-TK]` Ch. 1 (*The Front Room*), Ch. 8 (*Monitoring DW Usage*)
- **Kompetensi & Hands-On**:
  - Merancang **Semantic Layer** di Apache Superset di atas Star Schema `pg-dw`:
    - Physical Datasets (Star Schema views `dw.v_*` yang ramah bisnis) & Virtual Datasets untuk **Drill-Across Multi-Fact** (Sales vs Inventory vs Procurement).
    - **Certified Metrics** (Gross Margin %, Inventory Turnover, Days of Supply, On-Time Delivery Rate, DQ Pass Rate) & Calculated Columns.
  - Mengonfigurasi **RBAC & Row-Level Security (RLS)**: membuat role `Regional_Manager_Java` sehingga user tersebut otomatis hanya melihat toko & penjualan di region `Java`, tanpa mengubah SQL dashboard!
  - Konfigurasi **Query Caching** & pemanfaatan Aggregate Tables untuk performa dashboard sub-detik.
  - Membangun 3 Dashboard Produksi Lengkap (disertai file ekspor `.zip` di `solution/`):
    1. **Executive Omnichannel Command Center** (KPI cards, Revenue & Margin trend, Drill-Across Sales vs Stockout Risk, Promo Lift, Store Region Map/Breakdown).
    2. **Supply Chain, Fulfillment & Customer Intelligence** (Order Fulfillment SLA Funnel, Procurement Spend by Currency/Vendor, Mini-Dim Customer Demographics Cohort, Category Hierarchy Roll-up).
    3. **DW Operations & Data Quality Monitor** (ETL Batch Duration & Throughput, Row Reconciliation Status, DQ Error Trend by Rule & Source dari `meta.*` dan `dq.*`).
- **Estimasi Waktu**: 4–5 jam.

---

## 4. Ringkasan Cakupan 34 Subsystems Kimball

| Kelompok Subsystem Kimball | Modul yang Mengimplementasikan |
|---|---|
| **Extracting (1–3)**: Profiling, CDC/Watermark, Extract | Modul 01, Modul 02 |
| **Cleaning & Conforming (4–8)**: Cleaning, Error Event, Audit Dim, Deduplicating, Conforming | Modul 03 |
| **Delivering Dimensions (9–14)**: SCD 0–6, Surrogate Keys, Hierarchy/Bridge, Special Dims (Date/Junk/Role-Playing/Mini-Dim), Dimension Manager | Modul 04, Modul 05, Modul 06 |
| **Delivering Facts (15–21)**: Fact Builders (Transaction, Periodic, Accumulating, Factless), SK Pipeline, Aggregates, Multi-Currency/Allocation, Late-Arriving Data, Partitioning/Acceleration | Modul 07, Modul 08, Modul 09, Modul 10 |
| **Managing ETL (22–34)**: Orchestration, Scheduling, Restartability/Idempotency, Metadata, Reconciliation, Security/RLS, Lineage, Monitoring | Modul 11, Modul 12 |
