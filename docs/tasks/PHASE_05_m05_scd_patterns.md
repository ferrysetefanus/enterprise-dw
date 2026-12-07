# PHASE 05 (Modul 05) — Slowly Changing Dimensions (SCD Types 0, 1, 2, 3, 4/Mini-Dim, 5 & 6)

## 1. Tujuan Modul
Menguasai seluruh taksonomi **Kimball Slowly Changing Dimensions (Subsystem 9)** melalui dua pola implementasi enterprise di Apache Hop:
1. Built-in `Dimension Lookup / Update` + Type 3/6 enrichment pada `dw.dim_product` (Types 0, 1, 2, 3 & 6).
2. Enterprise **MD5 Hash-Diff Pipeline** + **Mini-Dimension Type 4** (`dw.dim_customer_demographics`) + **Type 5 Current Outrigger** pada `dw.dim_customer` (Types 0, 1, 2, 4 & 5).

## 2. Prasyarat & Referensi Buku Kimball
- **Prasyarat Fase**: `PHASE_04` lulus 100%.
- **Referensi Buku (`resource/`)**:
  - `[DW-TK]` Ch. 5 (*Procurement — SCD Types 0 through 7*), Ch. 8 (*CRM — Mini-Dimensions & Outriggers*)
  - `[ETL-TK]` Ch. 5 (*Implementing SCD 1/2/3, Big Dimensions, Hash/CRC Change Detection*)
  - `[DW-TK]` Ch. 19 (*Subsystem 9: Slowly Changing Dimension Manager*)
- **Skill Wajib**: Baca `apache-hop-development`.

## 3. Deliverables (File Target)
1. `modules/m05_scd_patterns/README.md` — Tabel perbandingan lengkap SCD Types 0–7, kapan memilih masing-masing, arsitektur Mini-Dimension + Outrigger, dan kelebihan Hash-Diff untuk dimensi besar.
2. `modules/m05_scd_patterns/LAB.md` — Panduan hands-on step-by-step memuat Day 1 -> menjalankan perubahan Day 2 -> memverifikasi riwayat SCD dengan query SQL.
3. `modules/m05_scd_patterns/sql/01_create_scd_dimensions.sql` — DDL:
   - `dw.dim_product` (kolom lengkap sesuai `docs/ARCHITECTURE.md`: `launch_date` [T0], `product_name` [T1], `brand`, `category_code`, `category_name`, `price_tier` [T2], `prior_category_name` [T3], `current_category_name` [T6], `effective_from`, `effective_to`, `is_current`, `row_version`, `row_hash`, `is_inferred`, `audit_sk`) + seed `-1` & `-2`.
   - `dw.dim_customer_demographics` (Mini-Dimension Type 4: `demographics_sk`, `age_band`, `income_tier`, `loyalty_tier`, `rfm_segment`, `audit_sk`) + seed `-1` & `-2`.
   - `dw.dim_customer` (`registration_date` [T0], `full_name`, `email` [T1], `city`, `region` [T2], `current_demographics_sk` [T5 FK ke `dim_customer_demographics`], `effective_from`, `effective_to`, `is_current`, `row_version`, `row_hash`, `is_inferred`, `audit_sk`) + seed `-1` & `-2`.
4. Solusi Apache Hop di `hop/project/solution/m05/`:
   - `pl_dw_dim_product_scd.hpl` — Memakai `Dimension Lookup / Update` (Type 2 untuk `brand`/`category_code`/`category_name`/`price_tier`, Type 1 punch-through untuk `product_name` & `current_category_name` [T6], Type 3 `prior_category_name`, Type 0 `launch_date`) + post-step menjaga konsistensi `is_current` dan `effective_to = '9999-12-31'`.
   - `pl_dw_dim_customer_demographics.hpl` — Memuat kombinasi unik profil demografi ke `dw.dim_customer_demographics` (`Combination Lookup / Update` / `Insert / Update`).
   - `pl_dw_dim_customer_hash_scd.hpl` — Pola enterprise **MD5 Hash-Diff**: `Add a checksum` (MD5 pada `city|region`) -> bandingkan terhadap versi `is_current = true` di `dw.dim_customer` (`Merge Rows (diff)` / `Stream Lookup` + `Filter Rows`):
     - Berubah T2 (`city`/`region`) -> tutup baris lama (`effective_to = batch_date - 1`, `is_current = false`) dan sisipkan versi baru (`row_version + 1`, `effective_from = batch_date`, `effective_to = '9999-12-31'`).
     - Berubah T1/T5 saja (`full_name`/`email`/`current_demographics_sk`) -> update in-place tanpa menambah versi baru!
     - T0 (`registration_date`) tidak pernah tertimpa.
   - `wf_load_scd_dims.hwf` — Orkestrasi `pl_dw_dim_customer_demographics` -> `pl_dw_dim_product_scd` & `pl_dw_dim_customer_hash_scd`.
5. `modules/m05_scd_patterns/verify.py` — Auto-verifier (`--mode solution|workspace`).
6. Update `scripts/checkpoint.py` menambahkan step `m05`.

## 4. Spesifikasi Teknis & Pengujian Wajib
Verifier menjalankan transisi **Day 1 -> Day 2** dan memvalidasi kontrak eksak:
1. **SCD Type 2 Produk**: Tepat 5 produk yang berubah kategori/price_tier di Day 2 memiliki **2 baris** (`row_version = 1` dengan `is_current = false, effective_to = '2025-03-31'`; `row_version = 2` dengan `is_current = true, effective_from = '2025-04-01', effective_to = '9999-12-31'`).
2. **SCD Type 1 Produk**: 3 produk koreksi typo di Day 2 tetap hanya memiliki **1 baris** (`row_version = 1`) dengan `product_name` sudah ter-update.
3. **SCD Type 3 & Type 6 Produk**: Pada 5 produk yang berubah kategori, versi terbaru menyimpan kategori lama pada `prior_category_name` (T3), dan **kedua baris (v1 & v2)** memiliki `current_category_name` sama dengan kategori terbaru (T6)!
4. **SCD Type 2 + Type 4 + Type 5 Pelanggan**:
   - 10 pelanggan pindah kota di Day 2 memiliki 2 baris di `dim_customer`.
   - 25 pelanggan yang **hanya** naik tier demografi (tanpa pindah kota) **tidak menambah versi baris baru** di `dim_customer`, melainkan memperbarui `current_demographics_sk` (Type 5) merujuk ke baris baru di `dim_customer_demographics` (Type 4)!
5. **Integritas Rentang Tanggal**: 0 overlap tanggal efektif dan tepat 1 baris `is_current = true` per `sku_code` / `customer_code`.

## 5. Acceptance Criteria (Definition of Done)
1. `python scripts/checkpoint.py --prepare m05` -> exit code `0`.
2. `python modules/m05_scd_patterns/verify.py --mode solution` -> exit code `0` dengan semua 5 kelompok uji SCD `[PASS]`.
3. Re-run `wf_load_scd_dims.hwf` pada Day 2 sekali lagi tidak membuat versi duplikat (idempoten).
4. `python scripts/checkpoint.py --prepare m06` berjalan sukses.
