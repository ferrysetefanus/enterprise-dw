# PHASE 07 (Modul 07) — Transaction Fact Tables, Surrogate Key Pipeline & Factless Facts

## 1. Tujuan Modul
Membangun **Transaction Fact Table** utama (`dw.fact_retail_sales`) melalui **Kimball Surrogate Key Pipeline (Subsystems 15–16)** lengkap dengan Degenerate Dimension (`transaction_number`), point-in-time SCD2 lookup, serta **Factless Fact Table** (`dw.fact_promotion_coverage`) untuk analisis efektivitas promosi & produk promo yang tidak terjual, ditutup dengan **Mini-Lab Superset #3**.

## 2. Prasyarat & Referensi Buku Kimball
- **Prasyarat Fase**: `PHASE_06` lulus 100%.
- **Referensi Buku (`resource/`)**:
  - `[DW-TK]` Ch. 3 (*Retail Sales: Transaction Fact, Degenerate Dimension, Additive vs Non-Additive Facts, Factless Promotion Coverage*)
  - `[ETL-TK]` Ch. 6 (*Basic Fact Structure, Referential Integrity, Surrogate Key Pipeline, Factless Fact Tables*)
  - `[DW-TK]` Ch. 19 (*Subsystems 15–16*)
- **Skill Wajib**: Baca `apache-hop-development`.

## 3. Deliverables (File Target)
1. `modules/m07_transaction_factless_facts/README.md` — Teori Grain Declaration, Additive/Semi-Additive/Non-Additive Measures, Surrogate Key Pipeline, Degenerate Dimension, dan Factless Fact Table (*Coverage* vs *Event*).
2. `modules/m07_transaction_factless_facts/LAB.md` — Panduan hands-on lengkap PostgreSQL DDL, membangun Surrogate Key Pipeline di Apache Hop Web UI, query klasik *"What Didn't Sell on Promotion?"*, dan Mini-Lab Superset #3.
3. `modules/m07_transaction_factless_facts/sql/01_create_retail_sales_facts.sql` — DDL:
   - `dw.fact_retail_sales` (semua FK ke `dim_date`, `dim_time`, `dim_product`, `dim_store`, `dim_customer`, `dim_customer_demographics`, `dim_promotion`, `dim_channel`, `dim_employee`, `dim_junk_sales`, `dim_audit`; Degenerate Dimension `transaction_number`, `line_number`; measures `quantity`, `unit_price`, `unit_cost`, `gross_sales_amount`, `discount_amount`, `net_sales_amount`, `cost_amount`, `gross_profit_amount`, `is_reversal`; unique business key constraint pada `(transaction_number, line_number, is_reversal)` untuk idempotency).
   - `dw.fact_promotion_coverage` (`date_key`, `product_sk`, `store_sk`, `promotion_sk`, `audit_sk` dengan composite PK `(date_key, product_sk, store_sk, promotion_sk)`).
   - BI Views: `dw.v_bi_retail_sales` dan `dw.v_bi_promo_zero_sales` (LEFT JOIN `fact_promotion_coverage` vs `fact_retail_sales` untuk menemukan produk promo yang tidak terjual!).
4. Solusi Apache Hop di `hop/project/solution/m07/`:
   - `pl_dw_fact_retail_sales.hpl` — Surrogate Key Pipeline: membaca `ods.pos_sales_lines` (mengecualikan `is_deleted = true`), menghitung `date_key` (`YYYYMMDD`), `time_key` (`HHMM`), dan semua derived additive facts (`gross_sales_amount = quantity * unit_price`, `net_sales_amount = gross_sales_amount - discount_amount`, `cost_amount = quantity * unit_cost`, `gross_profit_amount = net_sales_amount - cost_amount`); lookup seluruh surrogate key (`Stream Lookup` untuk dimensi kecil & `Database Lookup` berbasis rentang `tx_date >= effective_from AND tx_date <= effective_to` untuk `dim_product` & `dim_customer`, fallback `-1`); tulis ke `dw.fact_retail_sales`. *(Pecah jadi 2 sub-pipeline jika mendekati batas 20 transforms!)*
   - `pl_dw_fact_promotion_coverage.hpl` — Membaca `ods.promotions`, mengekspansi `start_date..end_date` x `eligible_skus` x `eligible_stores`, lookup surrogate keys, dan memuat ke `dw.fact_promotion_coverage`.
   - `wf_load_retail_facts.hwf` — Orkestrasi kedua pipeline fact.
5. `modules/m07_transaction_factless_facts/solution/superset_m07_sales_promo.zip` (atau provisioning script) untuk Mini-Lab Superset #3 (*Omnichannel Daily Revenue & Margin* + *Zero-Sales Promoted Products Table*).
6. `modules/m07_transaction_factless_facts/verify.py` — Auto-verifier (`--mode solution|workspace`).
7. Update `scripts/checkpoint.py` menambahkan step `m07`.

## 4. Spesifikasi Teknis
- **Financial Tie-Out 100%**: `SUM(net_sales_amount)` pada `dw.fact_retail_sales` untuk batch Day 1 & Day 2 harus cocok hingga 2 desimal (`ABS(diff) < 0.01`) dengan `SUM(quantity * unit_price - discount_amount)` pada `ods.pos_sales_lines` (non-deleted).
- **Zero Broken FK**: Seluruh 11 kolom FK pada `dw.fact_retail_sales` tidak boleh mengandung `NULL` dan 100% valid secara referensial.
- **Factless Insight Proof**: Query `dw.v_bi_promo_zero_sales` wajib mengembalikan minimal 1 produk promo yang memiliki baris di `fact_promotion_coverage` tetapi **0 baris** di `fact_retail_sales` pada hari promo tersebut!

## 5. Acceptance Criteria (Definition of Done)
1. `python scripts/checkpoint.py --prepare m07` -> exit code `0`.
2. `python modules/m07_transaction_factless_facts/verify.py --mode solution` -> exit code `0`, semua cek `[PASS]`:
   - Financial tie-out Day 1 + Day 2 eksak.
   - Point-in-time `product_sk` cocok dengan versi SCD2 pada tanggal transaksi.
   - `fact_promotion_coverage` terisi dan `dw.v_bi_promo_zero_sales` menemukan produk promo tanpa penjualan.
   - Re-run pipeline pada batch sama tetap idempoten (0 duplikasi).
3. `python scripts/checkpoint.py --prepare m08` berjalan sukses.
