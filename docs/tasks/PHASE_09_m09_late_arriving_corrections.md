# PHASE 09 (Modul 09) — Late-Arriving Dimensions, Late-Arriving Facts & Fact Corrections

## 1. Tujuan Modul
Menangani 3 kasus tersulit di dunia nyata Data Warehouse (**Kimball Subsystems 19–20**):
1. **Late-Arriving Dimension (Inferred Member + Backfill)**: Membuat *inferred placeholder* saat fact datang mendahului master, lalu melakukan Type 1 *in-place backfill* ketika master tiba di batch `day3b` tanpa mengubah Surrogate Key.
2. **Late-Arriving Fact**: Memuat fakta yang datang terlambat (terjadi `2025-03-15`, baru diterima `2025-04-02`) dengan melakukan **historical point-in-time SCD2 lookup** agar terhubung ke versi dimensi historis yang tepat!
3. **Fact Corrections (Reversing / Negating Entries)**: Menerapkan koreksi akuntansi *non-destructive* pada `fact_retail_sales` memakai baris negasi (`is_reversal = true`) dan baris koreksi baru (bukan `DELETE` diam-diam).

## 2. Prasyarat & Referensi Buku Kimball
- **Prasyarat Fase**: `PHASE_08` lulus 100%.
- **Referensi Buku (`resource/`)**:
  - `[ETL-TK]` Ch. 5 (*Late-Arriving Dimensions*), Ch. 6 (*Late-Arriving Facts, Updating/Negating/Correcting Facts*)
  - `[DW-TK]` Ch. 19 (*Subsystems 19–20: Late-Arriving Data Handler*)
- **Skill Wajib**: Baca `apache-hop-development`.

## 3. Deliverables (File Target)
1. `modules/m09_late_arriving_corrections/README.md` — Teori Inferred Members, Historical Point-in-Time Lookup vs `is_current` trap, dan Accounting Reversal Pattern.
2. `modules/m09_late_arriving_corrections/LAB.md` — Panduan hands-on menjalankan batch `day3` (late-arriving & reversal) diikuti `day3b` (backfill master), serta inspeksi bukti SQL bahwa `product_sk` & `customer_sk` tetap stabil.
3. `modules/m09_late_arriving_corrections/sql/01_late_arriving_verification_views.sql` — Query/view audit untuk memeriksa status `is_inferred` pada `dim_product` & `dim_customer` serta trail reversal pada `fact_retail_sales`.
4. Solusi Apache Hop di `hop/project/solution/m09/`:
   - `pl_dw_inferred_dimension_handler.hpl` — Memindai `ods.pos_sales_lines` untuk `sku_code` atau `customer_code` yang belum ada di `dw.dim_product` / `dw.dim_customer`, lalu menyisipkan baris *Inferred Member* (`is_inferred = true`, `product_name = 'Inferred - Pending Master'`, `effective_from = '1900-01-01'`, `effective_to = '9999-12-31'`, `is_current = true`) sebelum Surrogate Key Pipeline fact berjalan!
   - `pl_dw_inferred_backfill.hpl` — Saat batch `day3b` datang membawa master resmi (`SKU-LATE-001..003`, `CUST-LATE-001..002`), melakukan **Type 1 in-place UPDATE** pada baris `is_inferred = true` (mengisi atribut lengkap & set `is_inferred = false`) **tanpa mengubah `product_sk` / `customer_sk`**!
   - `pl_dw_fact_late_and_reversal.hpl` — Memuat late-arriving facts Day 3 dengan range lookup `tx_date BETWEEN effective_from AND effective_to` (sehingga transaksi `2025-03-15` menunjuk ke `row_version = 1` kategori lama, BUKAN `row_version = 2`!) serta memproses transaksi koreksi dengan menyisipkan 1 baris negasi (`quantity = -old_qty`, `net_sales_amount = -old_amt`, `is_reversal = true`) + 1 baris koreksi baru.
   - `wf_handle_late_and_corrections.hwf` — Orkestrasi Day 3 -> Day 3b.
5. `modules/m09_late_arriving_corrections/verify.py` — Auto-verifier (`--mode solution|workspace`).
6. Update `scripts/checkpoint.py` menambahkan step `m09`.

## 4. Spesifikasi Teknis & Pengujian Wajib
1. **Inferred Member Creation (Day 3)**: `SKU-LATE-001..003` & `CUST-LATE-001..002` tercipta di `dim_product` / `dim_customer` dengan `is_inferred = true` dan seluruh transaksi Day 3 termuat ke `fact_retail_sales` dengan FK valid (bukan `-1`!).
2. **In-Place Backfill Proof (Day 3b)**: Catat nilai `product_sk` untuk `SKU-LATE-001` sebelum `day3b`; setelah `day3b` dijalankan, `product_sk` **tetap identik**, `is_inferred = false`, `product_name` sudah berisi nama produk asli, dan `JOIN` dari `fact_retail_sales` otomatis menampilkan nama produk asli tanpa perlu menyentuh tabel fact!
3. **Historical SCD2 Lookup Proof**: Ke-5 late-arriving facts bertanggal `2025-03-15` menunjuk ke `product_sk` dengan `row_version = 1` (`effective_to = '2025-03-31'`), BUKAN `row_version = 2`!
4. **Accounting Reversal Proof**: Transaksi koreksi memiliki baris asli + baris `is_reversal = true` yang saling meniadakan, plus baris nilai koreksi yang menghasilkan net total akurat.

## 5. Acceptance Criteria (Definition of Done)
1. `python scripts/checkpoint.py --prepare m09` -> exit code `0`.
2. `python modules/m09_late_arriving_corrections/verify.py --mode solution` -> exit code `0`, seluruh 4 skenario uji `[PASS]`.
3. `python scripts/checkpoint.py --prepare m10` berjalan sukses.
