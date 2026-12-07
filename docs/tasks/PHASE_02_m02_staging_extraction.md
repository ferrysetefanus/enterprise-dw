# PHASE 02 (Modul 02) — Staging Area, Multi-Source Extraction & Incremental Watermark

## 1. Tujuan Modul
Membangun **Back Room Staging Area (`stg.*`)** dan mekanisme **Incremental Extraction (Subsystems 2–3)** lintas sumber heterogen (PostgreSQL OLTP + CSV + JSON) menggunakan tabel watermark `meta.etl_watermark` serta deteksi soft-delete, dirangkai dalam satu workflow Apache Hop `wf_extract_all.hwf`.

## 2. Prasyarat & Referensi Buku Kimball
- **Prasyarat Fase**: `PHASE_01` lulus 100%.
- **Referensi Buku (`resource/`)**:
  - `[ETL-TK]` Ch. 2 (*To Stage or Not to Stage, Designing the Staging Area*), Ch. 3 Part 2–3 (*Extracting Relational, Flat Files, Changed Data, Detecting Deletes*)
  - `[DW-TK]` Ch. 19 (*Subsystems 2–3: Change Data Capture & Extract System*)
- **Skill Wajib**: Baca `apache-hop-development` (`STANDARDS.md`, `TRANSFORMS_INPUT_OUTPUT.md`).

## 3. Deliverables (File Target)
1. `modules/m02_staging_extraction/README.md` — Teori Staging Area, Full vs Incremental High-Watermark, Extract dari DB/CSV/JSON, dan strategi deteksi delete.
2. `modules/m02_staging_extraction/LAB.md` — Panduan hands-on lengkap membangun tabel `stg.*`, `meta.etl_watermark`, 4 pipeline extract, dan `wf_extract_all.hwf`, lalu menguji transisi `day1` -> `day2`.
3. `modules/m02_staging_extraction/sql/01_create_staging_and_watermark.sql` — DDL:
   - `meta.etl_watermark` (`source_name` PK, `last_watermark_ts`, `last_batch_name`, `updated_at`) + seed awal `1970-01-01 00:00:00`.
   - Tabel staging: `stg.categories`, `stg.products`, `stg.stores`, `stg.employees`, `stg.pos_transactions`, `stg.pos_transaction_items`, `stg.ecom_orders`, `stg.ecom_order_items`, `stg.inventory_snapshots`, `stg.purchase_orders`, `stg.purchase_order_items`, `stg.crm_customers`, `stg.promotions`, `stg.vendor_catalog`, `stg.fx_rates` (semua ditambah kolom teknis `_batch_name`, `_extracted_at`).
4. Solusi Apache Hop di `hop/project/solution/m02/` (masing-masing `< 20` transforms, `< 15` actions):
   - `pl_stg_extract_oltp_master.hpl` — Extract `categories`, `products`, `stores`, `employees` dari `oltp_db` berdasarkan watermark `updated_at > last_watermark_ts` (atau full snapshot master kecil sesuai kontrak) ke `stg.*`.
   - `pl_stg_extract_oltp_tx.hpl` — Incremental extract berbasis watermark untuk `pos_transactions` (termasuk `is_deleted`), `pos_transaction_items`, `ecom_orders`, `ecom_order_items`, `inventory_snapshots`, `purchase_orders`, `purchase_order_items` + update `meta.etl_watermark`. *(Pecah jadi 2 sub-pipeline jika >18 transforms!)*
   - `pl_stg_extract_csv.hpl` — Extract `${LANDING_DIR}/${BATCH_NAME}/crm_customers_${BATCH_NAME}.csv` & `promotions_${BATCH_NAME}.csv` via `CSV File Input` ke `stg.crm_customers` & `stg.promotions`.
   - `pl_stg_extract_json.hpl` — Extract `${LANDING_DIR}/${BATCH_NAME}/vendor_catalog_${BATCH_NAME}.json` & `fx_rates_${BATCH_NAME}.json` via `JSON Input` ke `stg.vendor_catalog` & `stg.fx_rates`.
   - `wf_extract_all.hwf` — Master Extract Workflow (`START` -> `WRITE_TO_LOG` parameter `${BATCH_NAME}` -> jalankan seluruh pipeline extract -> `SUCCESS`).
5. `modules/m02_staging_extraction/verify.py` — Auto-verifier (`--mode solution|workspace`).
6. Update `scripts/checkpoint.py` agar `--prepare m03` mengeksekusi `m01` + `m02` (Day 1) secara bersih.

## 4. Spesifikasi Teknis
- Setiap pipeline staging harus menerima parameter `${BATCH_NAME}` (default `day1`) dan mengisi kolom `_batch_name`.
- Sebelum memuat batch baru ke `stg.*`, hapus hanya baris dengan `_batch_name = '${BATCH_NAME}'` (atau truncate per batch sesuai strategi) agar **idempoten** bila `day1` dijalankan dua kali.
- Verifier harus menguji:
  1. Eksekusi `wf_extract_all.hwf` dengan `-p BATCH_NAME=day1` -> semua tabel `stg.*` terisi sesuai ekspektasi Day 1 & `meta.etl_watermark` ter-update ke timestamp akhir Day 1.
  2. Menjalankan `data_generator.py --batch day2` lalu `wf_extract_all.hwf -p BATCH_NAME=day2` -> hanya delta perubahan Day 2 (termasuk 2 baris `is_deleted = true`) yang terekstrak untuk tabel transaksional, dan watermark maju ke Day 2!

## 5. Acceptance Criteria (Definition of Done)
1. `python scripts/checkpoint.py --prepare m02` -> exit code `0`.
2. Seluruh file `.hpl`/`.hwf` di `hop/project/solution/m02/` memenuhi standar `apache-hop-development` (<20 transforms, <15 actions, `<notepads>`, `${PROJECT_HOME}`/`${LANDING_DIR}`).
3. `python modules/m02_staging_extraction/verify.py --mode solution` -> exit code `0`, membuktikan:
   - Ekstraksi Day 1 penuh (DB + CSV + JSON) akurat 100%.
   - Ekstraksi Day 2 incremental menangkap delta & soft-delete dengan benar serta memajukan `meta.etl_watermark`.
   - Re-run Day 2 tidak menghasilkan duplikasi baris di `stg.*`.
4. `python scripts/checkpoint.py --prepare m03` berjalan sukses.
