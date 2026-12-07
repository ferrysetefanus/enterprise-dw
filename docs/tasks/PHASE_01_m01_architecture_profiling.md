# PHASE 01 (Modul 01) — Arsitektur Kimball, Enterprise Bus Matrix & Source Data Profiling

## 1. Tujuan Modul
Mengenalkan peserta pada arsitektur 5-schema Data Warehouse Kimball, membedakan skema 3NF OLTP vs Star Schema, melakukan *Data Profiling* pada sumber OLTP & flat files (Subsystem 1), menyiapkan konfigurasi proyek Apache Hop (`novaretail`), serta menguji koneksi `pg-dw` di Apache Superset SQL Lab.

## 2. Prasyarat & Referensi Buku Kimball
- **Prasyarat Fase**: `PHASE_00` lulus 100%.
- **Referensi Buku (`resource/`)**:
  - `[DW-TK]` Ch. 1 (*DW/BI & Dimensional Modeling Primer*), Ch. 2 (*Kimball Techniques Overview*), Ch. 17 (*Lifecycle Overview*), Ch. 18 (*Dimensional Modeling Process*)
  - `[ETL-TK]` Ch. 1 (*Back Room vs Front Room*), Ch. 2 (*ETL Data Structures*), Ch. 3 Part 1 (*Logical Data Map & Data Profiling*)
- **Skill Wajib**: Baca `apache-hop-development` sebelum membuat file `.hpl`.

## 3. Deliverables (File Target)
1. `modules/m01_architecture_profiling/README.md` — Teori Kimball 4-Step Design Process, Bus Matrix NovaRetail, 3NF vs Dimensional, dan pentingnya Data Profiling sebelum ETL.
2. `modules/m01_architecture_profiling/LAB.md` — Panduan hands-on step-by-step:
   - Part 1: Inspeksi skema 3NF `pg-oltp` & menjalankan query Data Profiling SQL (row count, null check, cardinality, orphan FK check, date range).
   - Part 2: Setup & verifikasi Project `novaretail`, Environment `dev`, dan JDBC Metadata (`oltp_db`, `dw_db`) di Apache Hop Web (`localhost:8080/ui`).
   - Part 3: Membangun pipeline pertama `pl_m01_source_profile.hpl` di `workspace/m01/` yang membaca tabel `products` & `pos_transaction_items`, menghitung ringkasan profil (`row_count`, `null_sku_count`, `min_price`, `max_price`), dan menyimpannya ke `meta.source_profile_snapshot`.
   - Part 4: Membuka Apache Superset SQL Lab (`localhost:8088`), memilih `NovaRetail DW (PostgreSQL)`, dan meng-query `meta.source_profile_snapshot`.
3. `modules/m01_architecture_profiling/sql/01_create_profile_table.sql` — Membuat `meta.source_profile_snapshot` (`profile_id`, `source_name`, `row_count`, `null_key_count`, `min_metric_val`, `max_metric_val`, `profiled_at`).
4. `modules/m01_architecture_profiling/sql/02_oltp_profiling_queries.sql` — Koleksi query profiling referensi untuk peserta.
5. `hop/project/solution/m01/pl_m01_source_profile.hpl` — Pipeline Apache Hop referensi (<20 transforms, S-curve 150px grid, `<notepads>`, native transforms: `Table Input` + `Group By` / `Memory Group By` + `Add Constants` + `Select Values` + `Table Output`).
6. `modules/m01_architecture_profiling/verify.py` — Auto-verifier (`--mode solution|workspace`).
7. Update `scripts/checkpoint.py` menambahkan step replay `m01` agar `--prepare m02` berjalan otomatis.

## 4. Spesifikasi Teknis
- Pipeline `pl_m01_source_profile.hpl` harus membaca dari koneksi `oltp_db` dan menulis ringkasan profil ke `dw_db` tabel `meta.source_profile_snapshot` untuk minimal 2 sumber (`products`, `pos_transaction_items`).
- Harus idempoten (truncate/upsert atau delete per `source_name` sebelum insert, atau timestamped snapshot dengan cek row count >= 2).
- `LAB.md` wajib mencantumkan screenshot-style deskripsi field UI Hop Web yang eksak (nama koneksi, SQL query, konfigurasi `Group By`, `Select Values`, `Table Output`).

## 5. Acceptance Criteria (Definition of Done)
1. `python scripts/checkpoint.py --prepare m01` -> exit code `0`.
2. Eksekusi `01_create_profile_table.sql` dan `hop-cli` untuk `solution/m01/pl_m01_source_profile.hpl` -> exit code `0`.
3. `python modules/m01_architecture_profiling/verify.py --mode solution` -> exit code `0` dengan semua cek `[PASS]`:
   - Metadata Hop (`oltp_db.json`, `dw_db.json`, `local.json`) valid.
   - File `.hpl` valid XML & memenuhi standar `apache-hop-development` (ada `<notepads>`, tidak ada hardcoded path).
   - `meta.source_profile_snapshot` terisi angka akurat sesuai populasi Day 1 di `pg-oltp`.
   - Koneksi Superset ke `pg-dw` sehat.
4. `python scripts/checkpoint.py --prepare m02` berjalan sukses.
