# PHASE 12 (Modul 12) — Enterprise BI & Analytics dengan Apache Superset (Front Room Mastery)

## 1. Tujuan Modul
Menuntaskan **Front Room Presentation & Enterprise BI** di atas seluruh Data Warehouse NovaRetail menggunakan **Apache Superset**:
1. Merancang **Semantic Layer** (Physical & Virtual Datasets, Certified Metrics, Calculated Columns, Drill-Across Views).
2. Mengonfigurasi **RBAC & Row-Level Security (RLS)** agar `Regional_Manager_Java` secara otomatis hanya dapat mengakses data region `Java`.
3. Membangun **3 Production Enterprise Dashboards** + ekspor versi terkendali `.zip`.
4. Menjalankan **End-to-End Full Course Regression (`scripts/run_all_tests.py`)** guna membuktikan seluruh 12 modul lulus 100% dari nol.

## 2. Prasyarat & Referensi Buku Kimball
- **Prasyarat Fase**: `PHASE_11` lulus 100%.
- **Referensi Buku (`resource/`)**:
  - `[DW-TK]` Ch. 1 (*The Publishing Metaphor & Front Room*), Ch. 17 (*BI Application Design & Lifecycle*), Ch. 3–6 (*Drill-Across Analytics*)
  - `[ETL-TK]` Ch. 1 (*The Front Room*), Ch. 8 (*Monitoring Data Warehouse Usage*)

## 3. Deliverables (File Target)
1. `modules/m12_enterprise_superset/README.md` — Teori Kimball Front Room, BI Semantic Layer, Certified Metrics, Drill-Across Anti-Fan-Out, Row-Level Security (RLS), dan Query Caching + Aggregate Routing.
2. `modules/m12_enterprise_superset/LAB.md` — Panduan hands-on langkah demi langkah di UI Apache Superset (`http://localhost:8088`):
   - Part 1: Mendaftarkan Datasets & mendefinisikan Certified Metrics (`Gross Margin %`, `Inventory Days of Supply`, `On-Time Delivery Rate`, `DQ Pass Rate`).
   - Part 2: Membangun 3 Production Dashboards lengkap (daftar eksak chart, tipe visualisasi, dimensi, metrik, dan filter dashboard).
   - Part 3: Membuat Role `Regional_Manager_Java`, user `manager_java`, dan aturan **Row-Level Security (`region = 'Java'`)** lalu login sebagai `manager_java` untuk membuktikan isolasi data!
   - Part 4: Mengaktifkan Cache & membandingkan waktu render chart berbasis `dw.v_bi_monthly_category_fast` (Aggregate Table).
   - Part 5: Export & Import Superset Asset Bundle (`.zip`).
3. `modules/m12_enterprise_superset/sql/01_create_bi_semantic_views.sql` — Memastikan seluruh Semantic Layer Views lengkap & terindeks optimal:
   - `dw.v_bi_executive_omnichannel`
   - `dw.v_bi_drill_across_store_monthly`
   - `dw.v_bi_supply_chain_fulfillment`
   - `dw.v_bi_customer_demographics_cohort`
   - `dw.v_bi_ops_dq_command_center`
4. `modules/m12_enterprise_superset/scripts/provision_superset_solution.py` — Script otomatis (via Superset REST API / CLI) untuk mem-provision:
   - Seluruh Datasets & Certified Metrics
   - 3 Production Dashboards:
     1. **NovaRetail Executive Omnichannel Command Center**
     2. **Supply Chain, Fulfillment & Customer Intelligence**
     3. **DW Operations & Data Quality Command Center**
   - Role `Regional_Manager_Java`, User `manager_java` (password `java123`), dan RLS Rule `region = 'Java'` pada dataset retail sales & store drill-across
   - Ekspor bundle referensi ke `modules/m12_enterprise_superset/solution/novaretail_enterprise_dashboards.zip`.
5. `modules/m12_enterprise_superset/verify.py` — Auto-verifier (`--mode solution|workspace`).
6. Finalisasi `scripts/run_all_tests.py` — Menjalankan verifikasi penuh Phase 00 + Modul 01 s.d. Modul 12 secara berurutan dan mencetak tabel skor akhir.

## 4. Spesifikasi Teknis & Pengujian Wajib
Verifier `m12` harus memvalidasi via Superset REST API (`http://localhost:8088/api/v1/...`) dan PostgreSQL:
1. Seluruh 5 Semantic Views di `pg-dw` valid, non-empty, dan bebas fan-out (`SUM(net_sales_amount)` cocok 100% dengan `dw.fact_retail_sales`).
2. Ke-3 Dashboard terdaftar di Superset dan masing-masing memiliki >= 4 chart aktif.
3. **RLS Isolation Proof (Live API Check)**:
   - Query data chart/dataset memakai token login `admin` -> mengembalikan **4 region** (`Java`, `Sumatra`, `Kalimantan`, `Sulawesi`).
   - Query data chart/dataset yang sama memakai token login `manager_java` -> **hanya mengembalikan 1 region (`Java`)** dan **0 baris** dari region lain!
4. File bundle ekspor `modules/m12_enterprise_superset/solution/novaretail_enterprise_dashboards.zip` ada dan valid ZIP berisi YAML Superset.

## 5. Acceptance Criteria (Definition of Done)
1. `python scripts/checkpoint.py --prepare m12` -> exit code `0`.
2. Provisioning solusi + `python modules/m12_enterprise_superset/verify.py --mode solution` -> exit code `0`, semua cek Semantic Layer, 3 Dashboards, RLS Isolation, dan Export Bundle `[PASS]`.
3. `python scripts/run_all_tests.py` -> exit code `0`, membuktikan **seluruh course (Phase 00 – Modul 12)** dapat dibangun ulang dan lulus 100% secara deterministik!
