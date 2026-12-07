# PHASE 10 (Modul 10) — PostgreSQL DW Performance Engineering: Partitioning, Indexing & Aggregate Tables

## 1. Tujuan Modul
Menguasai rekayasa performa fisik Data Warehouse di PostgreSQL 16 & Apache Hop (**Kimball Subsystems 17, 21 & ETL Toolkit Ch. 6–7**) pada skala **1.000.000+ baris**:
1. **Declarative Range Partitioning** bulanan (`date_key`) & pembuktian *Partition Pruning*.
2. **Indexing Strategy**: BRIN Index vs Composite B-Tree pada Star Schema.
3. **Bulk Loading**: `PostgreSQL Bulk Loader` (`COPY`) di Apache Hop vs standard `Table Output`.
4. **Shrunken Conformed Dimensions & Aggregate Fact Tables** (`dw.dim_month`, `dw.dim_product_category`, `dw.agg_sales_monthly_category`, `dw.agg_inventory_weekly_warehouse`) + tie-out 100% terhadap tabel atomik.
5. **Mini-Lab Superset #5**: Perbandingan kecepatan query dashboard atomik vs aggregate table.

## 2. Prasyarat & Referensi Buku Kimball
- **Prasyarat Fase**: `PHASE_09` lulus 100%.
- **Referensi Buku (`resource/`)**:
  - `[ETL-TK]` Ch. 6 (*Managing Indexes, Managing Partitions, Aggregations & Design Requirements*), Ch. 7 (*Bulk Loaders, Sorting, Managing DB Features, Avoiding Triggers/Scalar Functions*)
  - `[DW-TK]` Ch. 19 (*Subsystem 17: Aggregate Builder, Subsystem 21: OLAP/Acceleration*)
- **Skill Wajib**: Baca `apache-hop-development`.

## 3. Deliverables (File Target)
1. `modules/m10_postgres_performance_aggregates/README.md` — Teori PostgreSQL Declarative Partitioning, B-Tree vs BRIN, mekanisme `COPY` bulk load, prinsip Shrunken Dimensions & Kimball Aggregate Navigator.
2. `modules/m10_postgres_performance_aggregates/LAB.md` — Panduan hands-on menjalankan `--scale large` (1M baris), mengambil baseline `EXPLAIN (ANALYZE, BUFFERS)`, mengimplementasikan partitioning + indexing + bulk loader + aggregate tables, lalu membandingkan metrik eksekusi (*before vs after*) di PostgreSQL & Superset.
3. `modules/m10_postgres_performance_aggregates/sql/`:
   - `01_create_partitioned_sales_and_indexes.sql` — Membuat `dw.fact_retail_sales_part` (`PARTITION BY RANGE (date_key)`) dengan 12 partisi bulanan `202501`..`202512` + `DEFAULT` partition, BRIN index pada `date_key`, dan B-Tree composite index pada `(date_key, store_sk, product_sk)`, plus migrasi data & `ANALYZE`.
   - `02_create_shrunken_dims_and_aggregates.sql` — DDL `dw.dim_month`, `dw.dim_product_category`, `dw.agg_sales_monthly_category`, `dw.agg_inventory_weekly_warehouse`, serta BI view `dw.v_bi_monthly_category_fast`.
   - `03_benchmark_queries.sql` — 3 query analitik standar untuk membandingkan `EXPLAIN (ANALYZE, BUFFERS)` sebelum vs sesudah optimasi.
4. Solusi Apache Hop di `hop/project/solution/m10/`:
   - `pl_dw_bulk_load_sales_perf.hpl` — Pipeline pemuatan cepat memakai `PostgreSQL Bulk Loader` (atau batch `Table Output` dengan commit size tinggi + `COPY` benchmark comparison) untuk memuat batch besar ke `dw.fact_retail_sales_part`.
   - `pl_dw_build_aggregates.hpl` — Membangun & menyinkronkan `dw.dim_month`, `dw.dim_product_category`, `dw.agg_sales_monthly_category`, dan `dw.agg_inventory_weekly_warehouse` secara idempoten dengan `audit_sk`.
   - `wf_perf_and_aggregates.hwf` — Orkestrasi aggregate builder + `VACUUM ANALYZE` post-load step.
5. `modules/m10_postgres_performance_aggregates/solution/superset_m10_perf_comparison.zip` (atau provisioning script) untuk Mini-Lab Superset #5.
6. `modules/m10_postgres_performance_aggregates/verify.py` — Auto-verifier (`--mode solution|workspace`).
7. Update `scripts/checkpoint.py` menambahkan step `m10` (pada mode default agar cepat untuk Modul 11–12, tetap membangun struktur tabel partitioned & aggregates tanpa memaksa 1M baris kecuali flag `--scale large` diberikan).

## 4. Spesifikasi Teknis & Pengujian Wajib
1. **Partition Pruning Proof**: `EXPLAIN (FORMAT JSON)` untuk query filter `date_key BETWEEN 20250301 AND 20250331` pada `dw.fact_retail_sales_part` hanya memindai **1 partisi (`202503`)**, bukan seluruh 12 partisi!
2. **Aggregate Tie-Out 100%**: `SUM(net_sales_amount)` dan `SUM(quantity)` pada `dw.agg_sales_monthly_category` harus 100% identik (`ABS(diff) < 0.01`) dengan `dw.fact_retail_sales_part`!
3. **Index Verification**: `pg_indexes` menunjukkan keberadaan indeks `brin` pada `date_key` dan indeks B-Tree pada kunci Star Join.
4. **Performance Speedup Check**: Pada mode `--scale large` (~1M baris), query laporan bulanan per kategori pada `dw.agg_sales_monthly_category` lebih cepat minimal **10x** dibanding scan penuh tabel atomik tanpa partisi.

## 5. Acceptance Criteria (Definition of Done)
1. `python scripts/checkpoint.py --prepare m10` -> exit code `0`.
2. Uji `--scale large` + `python modules/m10_postgres_performance_aggregates/verify.py --mode solution` -> exit code `0`, Partition Pruning, BRIN Index, Aggregate Tie-Out, dan Speedup semuanya `[PASS]`.
3. `python scripts/checkpoint.py --prepare m11` berjalan sukses dalam mode cepat.
