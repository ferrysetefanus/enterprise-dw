# PHASE 11 (Modul 11) — Enterprise Orchestration, Metadata, Idempotency & Production Operations

## 1. Tujuan Modul
Mengintegrasikan seluruh pipeline dari Modul 02–10 menjadi **Master Enterprise Production Workflow** yang tangguh (**Kimball Subsystems 22–34**):
1. Orkestrasi DAG berlapis (`wf_master_daily_dw.hwf`) dengan sub-workflow modular (`< 15` actions per file).
2. Pencatatan Operational Metadata (`meta.etl_batch_run`, `meta.etl_step_log`, `meta.etl_reconciliation_log`).
3. **Financial & Row-Count Reconciliation Gate** otomatis di akhir batch.
4. **Idempotency & Restartability Drill**: double-run pada batch sama menghasilkan state DW 100% identik, dan failure-recovery mampu melanjutkan batch tanpa korupsi data.
5. Penjadwalan CLI terotomatisasi & dokumentasi **Data Lineage** end-to-end.

## 2. Prasyarat & Referensi Buku Kimball
- **Prasyarat Fase**: `PHASE_10` lulus 100%.
- **Referensi Buku (`resource/`)**:
  - `[ETL-TK]` Ch. 8 (*Operations: Scheduling, Load Dependencies, Restartability/Recovery, Performance KPIs, Security, Archiving*), Ch. 9 (*Metadata: Process Execution, Batch, Error Event, Lineage*)
  - `[DW-TK]` Ch. 19 (*Subsystems 22–34: Managing the ETL Environment*), Ch. 20 (*ETL System Process & Tasks*)
- **Skill Wajib**: Baca `apache-hop-development`.

## 3. Deliverables (File Target)
1. `modules/m11_orchestration_ops/README.md` — Teori Master DAG Design, Idempotency vs Restartability, Automated Reconciliation, ETL SLA Monitoring, Backup/Recovery, dan Data Lineage.
2. `modules/m11_orchestration_ops/LAB.md` — Panduan hands-on merakit `wf_master_daily_dw.hwf`, menjalankan **Idempotency Double-Run Test**, melakukan **Failure Injection & Recovery Drill**, serta menginspeksi `meta.*` dan Lineage Map.
3. `modules/m11_orchestration_ops/sql/01_create_ops_metadata.sql` — DDL:
   - `meta.etl_batch_run` (`batch_run_id`, `batch_name`, `started_at`, `ended_at`, `status`, `error_message`)
   - `meta.etl_step_log` (`step_log_id`, `batch_run_id`, `step_name`, `started_at`, `ended_at`, `rows_read`, `rows_written`, `rows_rejected`, `status`)
   - `meta.etl_reconciliation_log` (`recon_id`, `batch_run_id`, `check_name`, `source_value`, `target_value`, `variance`, `is_passed`, `checked_at`)
   - `meta.v_bi_etl_ops_health` (view BI siap pakai untuk Operations Dashboard di Modul 12).
4. Solusi Apache Hop di `hop/project/solution/m11/`:
   - `pl_meta_init_batch.hpl` & `pl_meta_close_batch.hpl` — Membuka & menutup status `meta.etl_batch_run` (`RUNNING` -> `SUCCESS` / `FAILED`).
   - `pl_meta_reconcile_dw.hpl` — Menjalankan 4 cek rekonsiliasi otomatis (POS Net Sales ODS vs `fact_retail_sales`, Atomic Sales vs `agg_sales_monthly_category`, Header PO Freight vs Allocated Line Freight, Customer Bridge Weight Sum = 1.0) -> menyimpan ke `meta.etl_reconciliation_log` dan memicu `Abort` bila ada `is_passed = false`!
   - `wf_sub_dimensions.hwf` — Mengorkestrasi `m04` + `m05` + `m06` + `m09` inferred handler (<15 actions).
   - `wf_sub_facts_and_aggs.hwf` — Mengorkestrasi `m07` + `m08` + `m09` late/reversal + `m10` aggregates (<15 actions).
   - `wf_master_daily_dw.hwf` — Master Production DAG (<15 actions):
     `START` -> `WRITE_TO_LOG` -> `pl_meta_init_batch` -> `wf_extract_all` -> `wf_dq_and_ods` -> `wf_sub_dimensions` -> `wf_sub_facts_and_aggs` -> `pl_meta_reconcile_dw` -> `pl_meta_close_batch` -> `SUCCESS` (dengan error path ke `pl_meta_close_batch` status `FAILED`).
5. `modules/m11_orchestration_ops/scripts/run_daily_schedule.ps1` & `run_daily_schedule.sh` — Wrapper CLI produksi untuk eksekusi terjadwal dengan logging file per batch.
6. `modules/m11_orchestration_ops/LINEAGE.md` — Tabel & diagram Mermaid Data Lineage lengkap (`Source -> stg -> dq/ods -> dw -> agg -> Superset`).
7. `modules/m11_orchestration_ops/verify.py` — Auto-verifier (`--mode solution|workspace`).
8. Update `scripts/checkpoint.py` menambahkan step `m11` (menjalankan `wf_master_daily_dw.hwf` penuh untuk `day1`, `day2`, `day3`, `day3b`!).

## 4. Spesifikasi Teknis & Pengujian Wajib
1. **End-to-End Master DAG Run**: Menjalankan `wf_master_daily_dw.hwf` berurutan untuk `day1`, `day2`, `day3`, `day3b` semuanya berstatus `SUCCESS` di `meta.etl_batch_run` dan seluruh cek di `meta.etl_reconciliation_log` bernilai `is_passed = true`!
2. **Idempotency Double-Run Proof**: Menjalankan `wf_master_daily_dw.hwf -p BATCH_NAME=day2` dua kali berturut-turut -> row counts dan total rupiah di `dw.fact_retail_sales`, `dw.fact_inventory_daily_snapshot`, `dw.fact_order_fulfillment`, `dw.fact_procurement_po`, `dw.dim_product`, dan `dw.dim_customer` **100% identik** antara run #1 dan run #2!
3. **Failure & Recovery Proof**: Simulasi batch gagal (misal parameter file/batch invalid) tercatat `status = 'FAILED'` di `meta.etl_batch_run`, dan eksekusi ulang batch valid setelahnya berhasil dengan status `SUCCESS`.

## 5. Acceptance Criteria (Definition of Done)
1. `python scripts/checkpoint.py --prepare m11` -> exit code `0`.
2. Seluruh `.hwf` dan `.hpl` di `hop/project/solution/m11/` patuh `<15` actions / `<20` transforms & seluruh aturan `STANDARDS.md`.
3. `python modules/m11_orchestration_ops/verify.py --mode solution` -> exit code `0`, End-to-End Run, Reconciliation Gate, Idempotency Double-Run, dan Failure Recording semuanya `[PASS]`.
4. `python scripts/checkpoint.py --prepare m12` menghasilkan Data Warehouse lengkap Day 1..Day 3b siap konsumsi penuh Apache Superset.
