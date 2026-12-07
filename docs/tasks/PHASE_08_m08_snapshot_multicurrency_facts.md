# PHASE 08 (Modul 08) — Periodic Snapshot, Accumulating Snapshot & Multi-Currency Allocation

## 1. Tujuan Modul
Menuntaskan 3 pola Fact Table fundamental Kimball lainnya sekaligus mempraktikkan **Drill-Across Multi-Fact**:
1. **Periodic Snapshot Fact** (`dw.fact_inventory_daily_snapshot`) & aturan **Semi-Additive Measures** (`qty_on_hand`).
2. **Accumulating Snapshot Fact** (`dw.fact_order_fulfillment`) yang barisnya di-update lintas waktu (*Day 1 -> Day 2 -> Day 3*) dengan 5 Role-Playing Date Keys dan metrik lag otomatis.
3. **Multi-Currency & Header-to-Line Allocation Fact** (`dw.fact_procurement_po`) untuk konversi FX (`IDR`/`USD`/`EUR` -> `USD`) dan alokasi ongkir header PO secara proporsional ke line-item.
4. **Mini-Lab Superset #4**: *Inventory Days-of-Supply (Drill-Across)* dan *Order Fulfillment SLA Funnel*.

## 2. Prasyarat & Referensi Buku Kimball
- **Prasyarat Fase**: `PHASE_07` lulus 100%.
- **Referensi Buku (`resource/`)**:
  - `[DW-TK]` Ch. 4 (*Inventory — Periodic Snapshot & Semi-Additive Measures*), Ch. 5 (*Procurement*), Ch. 6 (*Order Management — Accumulating Snapshot, Role-Playing Dates, Multi-Currency, Header-to-Line Allocation*)
  - `[ETL-TK]` Ch. 6 (*Periodic Snapshot, Accumulating Snapshot, Multi-Currency, Multiple UOM*)
- **Skill Wajib**: Baca `apache-hop-development`.

## 3. Deliverables (File Target)
1. `modules/m08_snapshot_multicurrency_facts/README.md` — Perbandingan 3 jenis Fact Kimball (Transaction vs Periodic Snapshot vs Accumulating Snapshot), jebakan Semi-Additive Measure, teknik Header-to-Line Allocation, Multi-Currency, dan pola Drill-Across SQL.
2. `modules/m08_snapshot_multicurrency_facts/LAB.md` — Panduan hands-on step-by-step PostgreSQL DDL, 3 pipeline Apache Hop, eksperimen update Accumulating Snapshot Day 1 -> Day 2, query Drill-Across Sales+Inventory, dan Mini-Lab Superset #4.
3. `modules/m08_snapshot_multicurrency_facts/sql/01_create_snapshot_procurement_facts.sql` — DDL:
   - `dw.fact_inventory_daily_snapshot` (PK `(date_key, product_sk, store_sk)`).
   - `dw.fact_order_fulfillment` (PK `(order_number, order_line_number)`, 6 Role-Playing Date FKs default `-2` jika milestone belum tercapai, lag columns `order_to_paid_days`, `paid_to_ship_days`, `ship_to_delivery_days`, `total_fulfillment_days`).
   - `dw.fact_procurement_po` (PK `(po_number, po_line_number)`, `po_date_key`, `expected_delivery_date_key`, `currency_rate_sk`, `po_amount_local`, `allocated_freight_local`, `total_landed_cost_local`, `total_landed_cost_usd`).
   - BI Views: `dw.v_bi_inventory_daily`, `dw.v_bi_order_fulfillment`, `dw.v_bi_procurement_po`, dan `dw.v_bi_drill_across_store_monthly` (menggabungkan `fact_retail_sales` + `fact_inventory_daily_snapshot` + `fact_procurement_po` secara aman per `(year_num, month_num, store_sk)` tanpa fan-out trap!).
4. Solusi Apache Hop di `hop/project/solution/m08/`:
   - `pl_dw_fact_inventory_snapshot.hpl` — Memuat snapshot harian `ods.inventory_snapshots` ke `dw.fact_inventory_daily_snapshot`, menghitung `qty_available = qty_on_hand - qty_reserved`, `inventory_value_amount = qty_on_hand * unit_cost`, `is_stockout = (qty_on_hand <= 0)`.
   - `pl_dw_fact_order_fulfillment.hpl` — Pola Accumulating Snapshot (`Insert / Update` berbasis `(order_number, order_line_number)`): mengubah tanggal milestone yang awalnya `-2` menjadi `YYYYMMDD` saat order maju status di Day 2, serta menghitung ulang kolom lag hari!
   - `pl_dw_fact_procurement_po.hpl` — Menghitung total line value per PO (`Group By`), mengalokasikan `header_freight_amount` secara proporsional `(line_amount / po_total_amount) * header_freight_amount` sehingga total alokasi line = 100% header freight, lalu lookup `dim_currency_rate` untuk menghitung `total_landed_cost_usd`.
   - `wf_load_snapshot_and_po_facts.hwf` — Orkestrasi ketiga pipeline.
5. `modules/m08_snapshot_multicurrency_facts/solution/superset_m08_supplychain.zip` (atau provisioning script) untuk Mini-Lab Superset #4.
6. `modules/m08_snapshot_multicurrency_facts/verify.py` — Auto-verifier (`--mode solution|workspace`).
7. Update `scripts/checkpoint.py` menambahkan step `m08`.

## 4. Spesifikasi Teknis
- **Accumulating Snapshot Mutation Proof**: Jumlah baris `dw.fact_order_fulfillment` untuk order Day 1 **tidak bertambah** setelah batch Day 2 dijalankan, melainkan 200 order yang berubah status di Day 2 mengalami update pada `shipped_date_key`/`delivered_date_key` (berubah dari `-2` ke `20250401`) dan `total_fulfillment_days >= 0` terisi!
- **Freight Allocation Tie-Out**: Untuk setiap `po_number`, `ABS(SUM(allocated_freight_local) - header_freight_amount) < 0.05` (nol nilai ongkir hilang atau terduplikasi!).
- **Multi-Currency Proof**: Terdapat transaksi `IDR`, `USD`, dan `EUR` yang semuanya memiliki `total_landed_cost_usd > 0` terkonversi tepat sesuai `dim_currency_rate`.
- **Anti-Fan-Out Drill-Across**: `SUM(net_sales_amount)` pada `dw.v_bi_drill_across_store_monthly` harus 100% identik dengan `SUM(net_sales_amount)` langsung di `dw.fact_retail_sales`!

## 5. Acceptance Criteria (Definition of Done)
1. `python scripts/checkpoint.py --prepare m08` -> exit code `0`.
2. `python modules/m08_snapshot_multicurrency_facts/verify.py --mode solution` -> exit code `0` dengan semua cek Periodic, Accumulating, Allocation, FX, dan Drill-Across `[PASS]`.
3. `python scripts/checkpoint.py --prepare m09` berjalan sukses.
