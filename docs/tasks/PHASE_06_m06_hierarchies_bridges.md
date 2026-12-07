# PHASE 06 (Modul 06) — Advanced Dimensions: Ragged Hierarchies & Multivalued Bridge Tables

## 1. Tujuan Modul
Menguasai teknik dimensi lanjutan Kimball (**Subsystem 11: Hierarchy Manager** & **Multivalued Dimensions**):
1. Mematerialisasi pohon kategori produk dengan kedalaman bervariasi (*Ragged / Variable-Depth Hierarchy*) ke dalam **Closure / Hierarchy Bridge Table** (`dw.bridge_product_category_hierarchy`).
2. Menangani atribut *many-to-many* pelanggan terhadap multi-segmen minat (`segment_groups`) menggunakan **Weighted Bridge Table** (`dw.bridge_customer_group`) agar query agregasi bebas dari *double counting*.
3. **Mini-Lab Superset #2**: Visualisasi *Category Roll-up* & perbandingan *Weighted vs Unweighted Impact Report*.

## 2. Prasyarat & Referensi Buku Kimball
- **Prasyarat Fase**: `PHASE_05` lulus 100%.
- **Referensi Buku (`resource/`)**:
  - `[DW-TK]` Ch. 8 (*CRM — Multivalued Dimensions, Customer Behavior Study Groups, Ragged/Variable-Depth Hierarchies*), Ch. 9 (*HR — Org Hierarchy Bridge*)
  - `[ETL-TK]` Ch. 5 (*Hierarchies & Bridge Tables*)
  - `[DW-TK]` Ch. 19 (*Subsystem 11: Hierarchy Manager*)
- **Skill Wajib**: Baca `apache-hop-development`.

## 3. Deliverables (File Target)
1. `modules/m06_hierarchies_bridges/README.md` — Teori Ragged Hierarchy Bridge (Closure Table: self-reference depth=0, ancestor->descendant, `is_bottom_leaf`), Multivalued Bridge dengan `weight_factor` vs Impact Report.
2. `modules/m06_hierarchies_bridges/LAB.md` — Panduan step-by-step DDL, Recursive CTE + Apache Hop pipelines (`Split Field to Rows`, `Group By` untuk hitung bobot `1.0 / group_count`), query uji anti-double-counting, dan Mini-Lab Superset #2.
3. `modules/m06_hierarchies_bridges/sql/01_create_hierarchy_and_bridges.sql` — DDL:
   - `dw.dim_category_node` (`category_sk`, `category_code`, `category_name`, `parent_category_code`, `level_depth`, `audit_sk`) + seed `-1`.
   - `dw.bridge_product_category_hierarchy` (`ancestor_category_sk`, `descendant_category_sk`, `depth_from_parent`, `is_top_root`, `is_bottom_leaf`, `audit_sk`).
   - `dw.dim_customer_group` (`group_sk`, `group_code`, `group_name`, `audit_sk`) + seed `-1`.
   - `dw.bridge_customer_group` (`customer_sk`, `group_sk`, `weight_factor NUMERIC(10,6)`, `audit_sk`).
   - View BI: `dw.v_bi_category_tree_rollup` dan `dw.v_bi_customer_group_distribution`.
4. Solusi Apache Hop di `hop/project/solution/m06/`:
   - `pl_dw_category_hierarchy_bridge.hpl` — Memuat `dw.dim_category_node` dari `ods.categories` dan membangun seluruh pasangan ancestor-descendant (termasuk depth 0 self-link) ke `dw.bridge_product_category_hierarchy` menggunakan PostgreSQL Recursive CTE via `Table Input` + `Select Values` + `Table Output` (truncate-rebuild idempoten per batch).
   - `pl_dw_customer_group_bridge.hpl` — Membaca `ods.crm_customers` (`segment_groups` berformat `VIP|TECH_LOVER`), memecah multi-nilai memakai native transform `Split Field to Rows`, memuat dimensi `dw.dim_customer_group`, menghitung jumlah grup per pelanggan (`Group By`) untuk menghitung `weight_factor = 1.0 / group_count`, melakukan lookup `customer_sk` & `group_sk`, dan menulis ke `dw.bridge_customer_group`.
   - `wf_load_bridges.hwf` — Orkestrasi kedua pipeline bridge.
5. `modules/m06_hierarchies_bridges/solution/superset_m06_bridge_charts.zip` (atau provisioning script) untuk Mini-Lab Superset #2.
6. `modules/m06_hierarchies_bridges/verify.py` — Auto-verifier (`--mode solution|workspace`).
7. Update `scripts/checkpoint.py` menambahkan step `m06`.

## 4. Spesifikasi Teknis
- Setiap node di `dw.dim_category_node` wajib memiliki 1 baris self-link (`ancestor_category_sk = descendant_category_sk` dengan `depth_from_parent = 0`).
- Jumlah total bobot per pelanggan di `dw.bridge_customer_group` **WAJIB** `ABS(SUM(weight_factor) - 1.0) < 0.0001` untuk setiap `customer_sk`!
- Pelanggan tanpa grup dipetakan ke `group_sk = -1` dengan `weight_factor = 1.0` agar tidak ada pelanggan hilang saat di-join ke bridge.

## 5. Acceptance Criteria (Definition of Done)
1. `python scripts/checkpoint.py --prepare m06` -> exit code `0`.
2. `python modules/m06_hierarchies_bridges/verify.py --mode solution` -> exit code `0`, semua cek `[PASS]`:
   - Depth pohon kategori bervariasi (terdeteksi depth 0, 1, 2, dan 3).
   - Setiap `customer_sk` di `dw.dim_customer` (versi current) memiliki `SUM(weight_factor) = 1.0` di `dw.bridge_customer_group`.
   - Query roll-up kategori dari root menjumlahkan tepat seluruh leaf product tanpa double counting.
   - View BI `dw.v_bi_category_tree_rollup` & `dw.v_bi_customer_group_distribution` valid.
3. `python scripts/checkpoint.py --prepare m07` berjalan sukses.
