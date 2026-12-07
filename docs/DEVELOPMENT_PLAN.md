# Rencana Development & Protokol Eksekusi AI Agent

Dokumen ini mengatur bagaimana seluruh course **NovaRetail Enterprise Data Warehouse** dibangun secara bertahap dan deterministik oleh AI agent (1 Fase = 1 Sesi atau 1 Subagent) menggunakan paket task spec di `docs/tasks/`.

---

## 1. Graf Dependensi Fase (Phase Execution DAG)

```mermaid
flowchart TD
    P00["Phase 00<br/>Infra Docker + Data Generator + Framework"] --> P01["Phase 01 (Modul 01)<br/>Architecture, Bus Matrix & Profiling"]
    P01 --> P02["Phase 02 (Modul 02)<br/>Staging & Multi-Source Extraction"]
    P02 --> P03["Phase 03 (Modul 03)<br/>DQ Screens, Quarantine & Audit Dim"]
    P03 --> P04["Phase 04 (Modul 04)<br/>Core Dims, Date/Time, Junk & Role-Playing"]
    P04 --> P05["Phase 05 (Modul 05)<br/>SCD Types 0, 1, 2, 3, 4/5 & 6"]
    P05 --> P06["Phase 06 (Modul 06)<br/>Ragged Hierarchies & Multivalued Bridges"]
    P05 --> P07["Phase 07 (Modul 07)<br/>Transaction Fact & Factless Promo Coverage"]
    P06 --> P08["Phase 08 (Modul 08)<br/>Periodic, Accumulating & Multi-Currency Facts"]
    P07 --> P08
    P07 --> P09["Phase 09 (Modul 09)<br/>Late-Arriving Dims/Facts & Corrections"]
    P08 --> P10["Phase 10 (Modul 10)<br/>PostgreSQL Partitioning, Indexing & Aggregates"]
    P09 --> P11["Phase 11 (Modul 11)<br/>Master Orchestration, Idempotency & Ops"]
    P10 --> P11
    P11 --> P12["Phase 12 (Modul 12)<br/>Enterprise Superset: Semantic Layer, RLS & Dashboards"]
```

> **Catatan Eksekusi Paralel**:
> - Jalur kritis adalah `P00 -> P01 -> P02 -> P03 -> P04 -> P05`.
> - Setelah `P05` selesai dan lulus verifikasi, `P06` dan `P07` tidak saling memblokir secara DDL (namun tetap direkomendasikan dijalankan berurutan agar `checkpoint.py` tetap linear tanpa konflik merge).
> - Setiap fase **wajib lulus 100% verifikasi live** (`verify.py --mode solution`) sebelum dinyatakan selesai.

---

## 2. Protokol Eksekusi Wajib untuk AI Agent (Agent SOP)

Saat Anda (sebagai AI agent) diberi tugas mengeksekusi sebuah file `docs/tasks/PHASE_XX_*.md`, ikuti 6 langkah wajib ini secara disiplin:

### Langkah 1 — Baca Kontrak Sebelum Menulis Kode
1. Baca `docs/ARCHITECTURE.md` (pastikan seluruh nama tabel, kolom, schema, port, dan variabel sesuai SSOT).
2. Baca file kontrak fase target: `docs/tasks/PHASE_XX_*.md`.
3. Jika fase melibatkan pembuatan/modifikasi file Apache Hop (`.hpl` / `.hwf`), **WAJIB baca skill `apache-hop-development`** beserta `STANDARDS.md` dan panduan XML transform terkait sebelum menulis XML apa pun.

### Langkah 2 — Siapkan Baseline Bersih
1. Pastikan container Docker berjalan (`docker compose -f infra/docker-compose.yml up -d`).
2. Untuk Phase 01–12, jalankan checkpoint pra-modul:
   ```bash
   python scripts/checkpoint.py --prepare mXX
   ```

### Langkah 3 — Bangun Artefak Teknis & Solusi Terverifikasi
1. Buat SQL DDL/DML di `modules/mXX_.../sql/`.
2. Buat pipeline/workflow Apache Hop di `hop/project/solution/mXX/` (patuhi limit `<20` transforms per `.hpl`, `<15` actions per `.hwf`, layout S/U-curve 150px grid, `<notepads>` wajib, parameterisasi `${PROJECT_HOME}`, native transforms first).
3. Daftarkan tahap modul ini ke dalam `scripts/checkpoint.py` agar modul berikutnya bisa me-replay modul ini secara otomatis.
4. Buat aset Apache Superset (SQL views + export bundle `.zip` jika diminta fase tersebut).

### Langkah 4 — Tulis Auto-Verifier (`verify.py`) & Uji Live End-to-End
1. Implementasikan `modules/mXX_.../verify.py` memakai shared library `scripts/verifier_lib.py` dengan dukungan flag `--mode solution` dan `--mode workspace`.
2. **WAJIB jalankan uji live** terhadap container Docker aktual (bukan sekadar cek sintaks statis!):
   - Jalankan SQL & pipeline solusi lewat `hop-cli` (`hop-run.sh`).
   - Jalankan `python modules/mXX_.../verify.py --mode solution` -> **wajib exit code 0 dengan seluruh check `[PASS]`**.
   - Jika gagal, perbaiki sampai benar-benar lulus 100%.

### Langkah 5 — Tulis Panduan Belajar (`README.md` & `LAB.md`) yang Sinkron 100% dengan Solusi
1. Tulis `modules/mXX_.../README.md` (Bahasa Indonesia + istilah teknis Inggris) mengikuti Template Bagian 3 di bawah.
2. Tulis `modules/mXX_.../LAB.md` langkah demi langkah (*build-from-scratch*).
3. **Aturan Anti-Drift**: Setiap nama tabel, nama kolom, nama file `.hpl`/`.hwf`, nama transform Apache Hop, parameter field di layar dialog Hop, hingga nama dataset/chart Superset di `LAB.md` **wajib 100% identik** dengan yang diuji di `verify.py` dan ada di `solution/`.

### Langkah 6 — Update Status & Handoff Ringkas
1. Jalankan regresi cepat (`python scripts/checkpoint.py --prepare mXX` lalu jalankan solusi + `verify.py --mode solution`) untuk memastikan idempoten dan reproducible dari nol.
2. Laporkan ringkasan file yang dibuat, hasil output aktual `verify.py`, dan catatan penting untuk fase berikutnya.

---

## 3. Standar Kualitas Materi Hands-On (Template Modul)

Setiap folder `modules/mXX_<slug>/` WAJIB memiliki struktur seragam:

### A. `README.md` (Teori Ringkas & Konteks Bisnis)
- **Header**: Judul modul, estimasi durasi, prasyarat checkpoint (`python scripts/checkpoint.py --prepare mXX`).
- **Tujuan Pembelajaran**: 3–5 poin terukur (*actionable outcomes*).
- **Peta Referensi Buku Kimball**: Referensi eksak bab & topik pada `[DW-TK]` dan `[ETL-TK]` di folder `resource/`.
- **Konsep Inti & Mengapa Penting di Enterprise**: Penjelasan ringkas, padat, dengan diagram Mermaid (skema tabel / alur data) dan anti-pattern yang sering terjadi di industri.
- **Skenario Bisnis NovaRetail**: Kasus konkret yang akan dikerjakan pada lab ini.

### B. `LAB.md` (Panduan Hands-On Anti-Mentok)
- **Persiapan**: Perintah reset checkpoint + verifikasi container aktif.
- **Langkah Terstruktur (Part 1: PostgreSQL, Part 2: Apache Hop, Part 3: Eksekusi & Inspeksi, Part 4: Mini-Lab Superset jika ada)**:
  - Untuk **PostgreSQL**: berikan spesifikasi skema & kolom yang harus dibuat, disertai *expandable hint* (`<details>`) jika peserta lupa sintaks spesifik.
  - Untuk **Apache Hop Web UI (`http://localhost:8080/ui`)**: sebutkan **secara eksplisit** path file yang dibuat di `workspace/mXX/`, nama tiap transform, pengaturan tab & kolom penting di dialog transform (koneksi, SQL/file path memakai `${PROJECT_HOME}`, key lookup, error handling hop, `Select Values`), dan alur koneksi antar-hop!
  - Untuk **Apache Superset (`http://localhost:8088`)**: sebutkan dataset/view target, tipe chart, dimensi/metrik, filter, dan validasi angka eksak yang seharusnya tampil di layar.
- **Troubleshooting Umum**: 3–5 error paling sering ditemui peserta (misal: JDBC connection, path `${PROJECT_HOME}`, tipe data tanggal, FK Unknown `-1`) beserta solusinya.
- **Verifikasi Mandiri**: Perintah `python modules/mXX_.../verify.py --mode workspace` dan cara membandingkan dengan `solution/`.

### C. `verify.py` (Auto-Verifier)
- Minimal mencakup 4 kategori pengecekan (disesuaikan per modul):
  1. **Artifact Check**: file `.hpl`/`.hwf`/SQL ada di path target dan valid XML.
  2. **Execution Check**: pipeline/workflow sukses dijalankan via `hop-cli` (exit code 0).
  3. **Data & Schema Integrity Check**: tabel/kolom/constraint ada, row count eksak/sesuai threshold deterministik, zero broken FK, aturan bisnis Kimball (SCD2 non-overlap, tie-out rupiah, quarantine count, dll.) terpenuhi.
  4. **BI / Operational Check** (bila relevan): view BI mengembalikan angka eksak, atau aset Superset terverifikasi.

---

## 4. Daftar Fase & Kontrak Eksekusi AI Agent

| Phase | File Task Spec | Target Folder Output | Fokus Utama |
|---|---|---|---|
| **Phase 00** | [PHASE_00_infra_and_data_gen.md](file:///C:/D/DS/PROJECT/enterprise-dw/docs/tasks/PHASE_00_infra_and_data_gen.md) | `infra/`, `scripts/`, `hop/project/` | Docker Compose (PG OLTP, PG DW, Hop Web/CLI, Superset), Data Generator Multi-Day, Framework `checkpoint.py` & `verifier_lib.py` |
| **Phase 01** | [PHASE_01_m01_architecture_profiling.md](file:///C:/D/DS/PROJECT/enterprise-dw/docs/tasks/PHASE_01_m01_architecture_profiling.md) | `modules/m01_architecture_profiling/` | Arsitektur 5-Schema, Bus Matrix, Data Profiling SQL & Hop, Setup Metadata Hop & Koneksi Superset |
| **Phase 02** | [PHASE_02_m02_staging_extraction.md](file:///C:/D/DS/PROJECT/enterprise-dw/docs/tasks/PHASE_02_m02_staging_extraction.md) | `modules/m02_staging_extraction/` | Staging `stg.*`, Watermark Incremental Extract (PG + CSV + JSON), Soft-Delete Detection, `wf_extract_all.hwf` |
| **Phase 03** | [PHASE_03_m03_dq_quarantine_audit.md](file:///C:/D/DS/PROJECT/enterprise-dw/docs/tasks/PHASE_03_m03_dq_quarantine_audit.md) | `modules/m03_dq_quarantine_audit/` | 3-Tier DQ Screens, Quarantine & `dq.fact_dq_error_event`, `dw.dim_audit`, Deduplication -> `ods.*`, Mini-Lab Superset #1 |
| **Phase 04** | [PHASE_04_m04_core_dimensions.md](file:///C:/D/DS/PROJECT/enterprise-dw/docs/tasks/PHASE_04_m04_core_dimensions.md) | `modules/m04_core_dimensions/` | `dim_date`, `dim_time`, Role-Playing Views, `dim_junk_sales`, Conformed Dims (`store`, `promo`, `channel`, `vendor`, `employee`) & Unknown `-1/-2` |
| **Phase 05** | [PHASE_05_m05_scd_patterns.md](file:///C:/D/DS/PROJECT/enterprise-dw/docs/tasks/PHASE_05_m05_scd_patterns.md) | `modules/m05_scd_patterns/` | SCD Types 0, 1, 2, 3, 4 (Mini-Dim), 5 (Outrigger) & 6 (Hybrid) pada `dim_product` & `dim_customer` + Hash-Diff Hop Pipeline |
| **Phase 06** | [PHASE_06_m06_hierarchies_bridges.md](file:///C:/D/DS/PROJECT/enterprise-dw/docs/tasks/PHASE_06_m06_hierarchies_bridges.md) | `modules/m06_hierarchies_bridges/` | Ragged Category Closure Bridge Table, Weighted Multivalued Customer-Group Bridge, Mini-Lab Superset #2 |
| **Phase 07** | [PHASE_07_m07_transaction_factless_facts.md](file:///C:/D/DS/PROJECT/enterprise-dw/docs/tasks/PHASE_07_m07_transaction_factless_facts.md) | `modules/m07_transaction_factless_facts/` | `fact_retail_sales` (Surrogate Key Pipeline + DD), `fact_promotion_coverage` (Factless), Mini-Lab Superset #3 |
| **Phase 08** | [PHASE_08_m08_snapshot_multicurrency_facts.md](file:///C:/D/DS/PROJECT/enterprise-dw/docs/tasks/PHASE_08_m08_snapshot_multicurrency_facts.md) | `modules/m08_snapshot_multicurrency_facts/` | `fact_inventory_daily_snapshot` (Semi-Additive), `fact_order_fulfillment` (Accumulating Snapshot), `fact_procurement_po` (FX + Freight Allocation), Mini-Lab Superset #4 |
| **Phase 09** | [PHASE_09_m09_late_arriving_corrections.md](file:///C:/D/DS/PROJECT/enterprise-dw/docs/tasks/PHASE_09_m09_late_arriving_corrections.md) | `modules/m09_late_arriving_corrections/` | Late-Arriving Dimensions (Inferred Member + Type 1 Backfill), Late-Arriving Facts (Historical SCD2 Lookup), Reversing/Negating Fact Entries |
| **Phase 10** | [PHASE_10_m10_postgres_performance_aggregates.md](file:///C:/D/DS/PROJECT/enterprise-dw/docs/tasks/PHASE_10_m10_postgres_performance_aggregates.md) | `modules/m10_postgres_performance_aggregates/` | Scale 1M Rows, Range Partitioning, BRIN/B-Tree Indexing, Hop Postgres Bulk Loader (`COPY`), Shrunken Dims & Aggregate Tables, Mini-Lab Superset #5 |
| **Phase 11** | [PHASE_11_m11_orchestration_ops.md](file:///C:/D/DS/PROJECT/enterprise-dw/docs/tasks/PHASE_11_m11_orchestration_ops.md) | `modules/m11_orchestration_ops/` | Master DAG Workflow (`wf_master_daily_dw.hwf`), Metadata Logging, Reconciliation Tie-Out, Idempotency Double-Run, Failure Recovery & Lineage |
| **Phase 12** | [PHASE_12_m12_enterprise_superset.md](file:///C:/D/DS/PROJECT/enterprise-dw/docs/tasks/PHASE_12_m12_enterprise_superset.md) | `modules/m12_enterprise_superset/` | Superset Semantic Layer, Drill-Across Views, Certified Metrics, Row-Level Security (RLS), Caching, 3 Production Dashboards + Export `.zip` & End-to-End Regression |

---

## 5. Cara Menjalankan Development oleh AI Agent

Anda (pemilik repo) dapat mengeksekusi rencana ini secara bertahap dengan memberi prompt singkat ke AI agent di sesi baru atau lewat subagent:

```text
Eksekusi docs/tasks/PHASE_00_infra_and_data_gen.md dengan mengikuti seluruh aturan di docs/ARCHITECTURE.md dan docs/DEVELOPMENT_PLAN.md. Pastikan seluruh Acceptance Criteria lulus 100% sebelum selesai.
```

Setelah Phase 00 selesai, lanjutkan berurutan ke `PHASE_01`, `PHASE_02`, ..., `PHASE_12`. Pada akhir Phase 12, jalankan `python scripts/run_all_tests.py` untuk memastikan seluruh 12 modul course lulus uji integrasi penuh dari nol hingga dashboard Superset.
