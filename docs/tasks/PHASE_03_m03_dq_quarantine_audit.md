# PHASE 03 (Modul 03) — Data Quality Screens, Quarantine & Audit Dimension

## 1. Tujuan Modul
Mengimplementasikan **Kimball Cleaning & Conforming Architecture (Subsystems 4–8)**: 3-Tier Data Quality Screens (Column, Structure, Business Rule), Error Event Schema (`dq.fact_dq_error_event`), tabel Quarantine (`dq.quarantine_*`), Audit Dimension (`dw.dim_audit`), Deduplication ke layer `ods.*`, dan **Mini-Lab Superset #1** untuk memantau kualitas data.

## 2. Prasyarat & Referensi Buku Kimball
- **Prasyarat Fase**: `PHASE_02` lulus 100%.
- **Referensi Buku (`resource/`)**:
  - `[ETL-TK]` Ch. 4 (*Error Event Table, Audit Dimension, Column/Structure/Business Rule Screens, Matching/Deduplication & Surviving*)
  - `[DW-TK]` Ch. 19 (*Subsystems 4–8: Cleaning, Error Event Schema, Audit Dimension, Deduplicating, Conforming*)
- **Skill Wajib**: Baca `apache-hop-development`.

## 3. Deliverables (File Target)
1. `modules/m03_dq_quarantine_audit/README.md` — Teori 3-Tier DQ Screens, Fatal vs Warning vs Reject, Error Event Schema, Audit Dimension, dan Deduplication.
2. `modules/m03_dq_quarantine_audit/LAB.md` — Panduan hands-on step-by-step (PostgreSQL DDL, Apache Hop DQ Gatekeeper pipelines dengan error-handling hops & native transforms, uji batch Day 3 Dirty Data, dan Mini-Lab Superset #1).
3. `modules/m03_dq_quarantine_audit/sql/01_create_dq_audit_ods.sql` — DDL:
   - `dw.dim_audit` + seed baris `-1` (`Unknown / System Seed`).
   - `dq.dim_dq_rule` + seed aturan DQ:
     - `COL_SKU_NOT_NULL` (COLUMN, FATAL, `pos_transaction_items`)
     - `BIZ_PRICE_POSITIVE` (BUSINESS, FATAL, `pos_transaction_items`)
     - `STR_STORE_EXISTS` (STRUCTURE, FATAL, `pos_transactions`)
     - `COL_EMAIL_FORMAT` (COLUMN, WARNING, `crm_customers`)
     - `BIZ_CUST_DEDUP` (BUSINESS, WARNING, `crm_customers`)
   - `dq.fact_dq_error_event`, `dq.quarantine_pos_sales`, `dq.quarantine_customers`.
   - `ods.*` (tabel bersih & terdeduplikasi untuk `ods.pos_sales_lines`, `ods.crm_customers`, `ods.products`, `ods.stores`, `ods.promotions`, `ods.vendors`, `ods.fx_rates`, `ods.ecom_orders`, `ods.inventory_snapshots`, `ods.purchase_orders`, semua membawa `audit_sk`).
   - View BI untuk Superset: `dq.v_bi_dq_summary`.
4. Solusi Apache Hop di `hop/project/solution/m03/`:
   - `pl_meta_start_audit.hpl` — Membuat baris baru di `dw.dim_audit` dan men-set variabel `${CURRENT_AUDIT_SK}`.
   - `pl_dq_clean_pos_sales.hpl` — Membaca `stg.pos_transactions` + `stg.pos_transaction_items`, menjalankan `Data Validator` / `Filter Rows` / `Stream Lookup` terhadap `stg.stores`:
     - Baris melanggar `FATAL` -> arahkan ke `dq.quarantine_pos_sales` + catat event ke `dq.fact_dq_error_event`.
     - Baris bersih -> standardisasi (`String Operations`) + stamp `audit_sk` -> tulis ke `ods.pos_sales_lines`.
   - `pl_dq_clean_customers.hpl` — Membaca `stg.crm_customers`, mendeteksi email invalid (WARNING: log ke `dq.fact_dq_error_event`, normalisasi menjadi `'invalid@unknown.local'` atau flag), mendeteksi duplikat `customer_code` (`Sort Rows` + `Unique Rows` mempertahankan `updated_at` terbaru sebagai Golden Record, membuang duplikat ke `dq.quarantine_customers` + `dq.fact_dq_error_event`) -> tulis Golden Record ke `ods.crm_customers`.
   - `pl_ods_passthrough_masters.hpl` — Membersihkan & memindahkan master lain (`products`, `stores`, `employees`, `promotions`, `vendors`, `fx_rates`, `categories`, `ecom_orders`, `inventory_snapshots`, `purchase_orders`) ke `ods.*` dengan `audit_sk`.
   - `wf_dq_and_ods.hwf` — Orkestrasi `pl_meta_start_audit` -> semua pipeline DQ & ODS -> update ringkasan `dq_pass_rate`, `rows_extracted`, `rows_rejected` pada `dw.dim_audit`.
5. `modules/m03_dq_quarantine_audit/solution/superset_m03_dq_charts.zip` (atau script provisioning chart/dataset Superset) untuk Mini-Lab Superset #1 (*DQ Error Count by Rule Severity* & *Pass vs Quarantine Rate by Source*).
6. `modules/m03_dq_quarantine_audit/verify.py` — Auto-verifier (`--mode solution|workspace`).
7. Update `scripts/checkpoint.py` menambahkan step `m03`.

## 4. Spesifikasi Teknis
- Harus diuji dengan batch **Day 3 Dirty Data** (selain Day 1 bersih):
  - Pada Day 1: 0 baris ditolak pada POS & CRM -> `dq_pass_rate = 100.0`.
  - Pada Day 3: tepat 15 baris dirty POS tertangkap di `dq.quarantine_pos_sales` & `dq.fact_dq_error_event` (0 baris dirty bocor ke `ods.pos_sales_lines`!); duplikat & email rusak CRM tertangkap di `dq.*`, dan `ods.crm_customers` memiliki `COUNT(*) = COUNT(DISTINCT customer_code)`.
- Setiap baris di `ods.*` wajib punya `audit_sk > 0` yang valid merujuk ke `dw.dim_audit`.

## 5. Acceptance Criteria (Definition of Done)
1. `python scripts/checkpoint.py --prepare m03` -> exit code `0`.
2. `python modules/m03_dq_quarantine_audit/verify.py --mode solution` -> exit code `0`:
   - Uji Day 1 bersih + uji Day 3 dirty keduanya `[PASS]`.
   - Nol baris `sku_code IS NULL`, `unit_price <= 0`, atau orphan `store_id` masuk ke `ods.pos_sales_lines`.
   - Nol duplikat `customer_code` di `ods.crm_customers`.
   - `dw.dim_audit` mencatat metrik `rows_extracted`, `rows_rejected`, `dq_pass_rate` secara akurat.
   - `dq.v_bi_dq_summary` mengembalikan data non-empty siap dipakai di Superset.
3. `python scripts/checkpoint.py --prepare m04` berjalan sukses.
