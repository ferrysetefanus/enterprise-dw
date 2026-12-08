# Module 01 — Arsitektur Kimball, Enterprise Bus Matrix & Source Data Profiling

**Estimasi durasi:** 120–150 menit  
**Prasyarat checkpoint:** `python scripts/checkpoint.py --prepare m01`  
**Prasyarat infrastruktur:** seluruh service Docker Compose (`pg-oltp`, `pg-dw`, `hop-web`, `hop-cli`, `superset`) berstatus `healthy`.

> Modul ini adalah gerbang masuk seluruh course. Di sini Anda tidak membangun fact table
> terlebih dahulu; Anda membangun **peta jalan** (arsitektur, bus matrix) dan **bukti kualitas
> data** (data profiling) yang menjadi kontrak bagi Modul 02–12.

---

## 1. Tujuan Pembelajaran

Setelah menyelesaikan modul ini, peserta mampu:

1. Menjelaskan arsitektur **Kimball 5-schema** (`stg`, `dq`, `ods`, `dw`, `meta`) dan perbedaan peran
   **Back Room** vs **Front Room** pada enterprise data warehouse.
2. Membedakan **model 3NF OLTP** dengan **Star Schema dimensional** dan menjelaskan mengapa
   surrogate key serta unknown member diperlukan.
3. Menyusun **Enterprise Bus Matrix** NovaRetail yang memetakan business process ke conformed
   dimensions sebagai kontrak integrasi lintas modul.
4. Menjalankan **Data Profiling** (row count, null, cardinality, orphan FK, date range,
   value distribution) pada `pg-oltp` sebelum menulis pipeline ETL.
5. Membangun pipeline Apache Hop pertama yang memprofilkan `products` dan
   `pos_transaction_items` secara **idempoten** ke `meta.source_profile_snapshot`, serta
   memverifikasi hasilnya dari Apache Superset SQL Lab.

---

## 2. Peta Referensi Buku Kimball

| Referensi | Bab / Topik | Relevansi dengan modul ini |
|---|---|---|
| `[DW-TK]` | Ch. 1 — *DW/BI & Dimensional Modeling Primer* | Perbedaan operational system vs DW/BI, star schema, grain. |
| `[DW-TK]` | Ch. 2 — *Kimball Techniques Overview* | Conformed dimension, bus matrix, surrogate key, slowly changing dimension. |
| `[DW-TK]` | Ch. 17 — *Lifecycle Overview* | Tiga jalur lifecycle: program, project, dan technical architecture. |
| `[DW-TK]` | Ch. 18 — *Dimensional Modeling Process* | Empat langkah desain: business process → grain → dimensions → facts. |
| `[ETL-TK]` | Ch. 1 — *Back Room vs Front Room* | Pemisahan area ETL, staging, dan presentation. |
| `[ETL-TK]` | Ch. 2 — *ETL Data Structures* | Struktur staging, metadata, dan audit. |
| `[ETL-TK]` | Ch. 3 Part 1 — *Logical Data Map & Data Profiling* | Profiling sumber sebelum extraction & transformation. |

---

## 3. Konsep Inti

### 3.1 Arsitektur 5-Schema NovaRetail

```mermaid
flowchart LR
    OLTP["pg-oltp<br/>3NF Sources"] --> STG
    FILES["data/landing<br/>CSV & JSON"] --> STG
    subgraph DW["pg-dw — Kimball Architecture"]
        STG["stg<br/>Raw Staging"] --> DQ["dq<br/>Error Event & Quarantine"]
        STG --> ODS["ods<br/>Cleansed & Conformed"]
        DQ --> ODS
        ODS --> DWS["dw<br/>Star Schema, Bridges, Aggregates"]
        META["meta<br/>Watermarks, Batch, Recon"]
        DWS --> BI["Superset<br/>Front Room"]
        DQ --> BI
        META --> BI
    end
```

| Schema | Peran Kimball | Akses |
|---|---|---|
| `stg` | Back Room staging, cermin mentah sumber per batch | Hanya ETL |
| `dq` | Error event, quarantine, audit pelanggaran kualitas | ETL + Ops dashboard |
| `ods` | Cleansed & conformed staging sebelum dimensi/fakta | ETL |
| `dw` | Presentation area: dimensions, facts, bridges, aggregates, `v_*` BI views | Superset |
| `meta` | Watermark, batch run, step log, reconciliation, profiling snapshot | ETL + Ops dashboard |

### 3.2 3NF vs Star Schema

| Aspek | OLTP 3NF (`pg-oltp`) | Star Schema (`pg-dw.dw`) |
|---|---|---|
| Tujuan | Konsistensi transaksi harian | Kemudahan analisis & performa query BI |
| Struktur | Ternormalisasi, banyak join | Fact + dimension, join sederhana |
| Key | Natural key / primary key operasional | Surrogate key (`*_sk`) + natural key sebagai atribut |
| Perubahan atribut | Ditimpa (current state) | Dilacak historis (SCD 0/1/2/3/6) |
| Null handling | Boleh sesuai aturan bisnis | Diganti unknown member `-1` / `-2` |

### 3.3 Kimball 4-Step Dimensional Design

1. **Pilih business process** — contoh: retail sales, order fulfillment, inventory snapshot,
   procurement, promotion coverage.
2. **Deklarasikan grain** — contoh: satu baris `fact_retail_sales` = satu line item POS/E-Com.
3. **Identifikasi dimensions** — date, time, product, store, customer, employee, promotion,
   vendor, channel, junk sales, currency rate, demographics.
4. **Identifikasi facts** — quantity, unit price, discount, cost, net sales, gross profit, dsb.

### 3.4 Enterprise Bus Matrix NovaRetail

Bus matrix di bawah adalah **kontrak integrasi** yang wajib diikuti Modul 02–12. Tanda `X`
berarti business process tersebut memakai conformed dimension terkait.

| Business Process | Date | Time | Product | Store | Customer | Employee | Promotion | Vendor | Channel | Junk Sales | Currency Rate | Demographics | Audit |
|---|:--:|:--:|:--:|:--:|:--:|:--:|:--:|:--:|:--:|:--:|:--:|:--:|:--:|
| Retail Sales (POS & E-Com) | X | X | X | X | X | X | X |  | X | X |  | X | X |
| Order Fulfillment | X | X | X | X | X |  | X |  | X |  |  | X | X |
| Inventory Daily Snapshot | X |  | X | X |  |  |  | X |  |  |  |  | X |
| Procurement PO | X |  | X | X |  | X |  | X |  |  | X |  | X |
| Promotion Coverage (factless) | X |  | X | X |  |  | X |  |  |  |  |  | X |

> **Aturan conformed dimension:** nama kolom, natural key, dan arti bisnis sebuah dimension
> tidak boleh berubah antar business process. Perbedaan peran (misal `dim_date` untuk
> `order_date_key` vs `paid_date_key`) diselesaikan dengan **role-playing views**, bukan
> dengan menduplikasi definisi dimension.

### 3.5 Mengapa Data Profiling Wajib Sebelum ETL

Data profiling menjawab pertanyaan yang tidak boleh diasumsikan:

- Berapa **row count** aktual per sumber? (validasi ekstraksi)
- Berapa **null / blank** pada business key? (menentukan unknown member & DQ rule)
- Berapa **cardinality** atribut? (menentukan dimension vs junk dimension)
- Apakah ada **orphan foreign key**? (menentukan urutan load dimensi)
- Berapa **date range** data? (menentukan partisi & watermark)
- Bagaimana **value distribution** atribut low-cardinality? (menentukan junk dimension)

Tanpa profiling, tim ETL biasanya baru menemukan masalah setelah fact table tie-out gagal —
jauh lebih mahal untuk diperbaiki.

### 3.6 Anti-Pattern yang Sering Terjadi

| Anti-pattern | Dampak | Cara Benar |
|---|---|---|
| Langsung menulis fact table tanpa profiling | Null/orphan merambat ke presentation area | Profiling & DQ screen lebih dulu |
| Memakai natural key sebagai primary key fact | Join lambat, riwayat SCD kacau | Surrogate key + natural key sebagai atribut |
| Hardcode path lokal di pipeline | Pipeline tidak portabel ke container | `${PROJECT_HOME}`, `${LANDING_DIR}` |
| Truncate seluruh tabel profil setiap run | Race condition antar branch paralel | Delete per `source_name` lalu insert |
| Menyamakan dimensi dan tabel OLTP | Analis dipaksa memahami 3NF | Star schema dengan conformed dimensions |

---

## 4. Skenario Bisnis NovaRetail

NovaRetail adalah jaringan ritel dengan 12 toko di 4 region (Java, Sumatra, Kalimantan,
Sulawesi), kanal POS dan E-Commerce, 150 produk dalam kategori ragged 2–4 level, 500 pelanggan
dengan demografi dan multi-grup, 20 vendor, serta 15 promosi. Hari pertama simulasi berisi
90 hari historis (`2025-01-01` s.d. `2025-03-31`).

Sebagai **Data Warehouse Architect**, tugas Anda pada modul ini:

1. Memetakan seluruh sumber ke 5 schema DW.
2. Menyusun bus matrix yang akan dipakai seluruh modul berikutnya.
3. Membuktikan kualitas data Day 1 melalui query profiling di `pg-oltp`.
4. Mengotomatiskan profiling `products` dan `pos_transaction_items` ke
   `meta.source_profile_snapshot` memakai Apache Hop.
5. Membuktikan bahwa hasil profiling dapat dibaca dari Superset.

---

## 5. Deliverables Modul

| Artefak | Path |
|---|---|
| Teori & bus matrix | `modules/m01_architecture_profiling/README.md` |
| Panduan hands-on | `modules/m01_architecture_profiling/LAB.md` |
| DDL snapshot profil | `modules/m01_architecture_profiling/sql/01_create_profile_table.sql` |
| Query profiling referensi | `modules/m01_architecture_profiling/sql/02_oltp_profiling_queries.sql` |
| Pipeline referensi | `hop/project/solution/m01/pl_m01_source_profile.hpl` |
| Workflow referensi | `hop/project/solution/m01/wf_m01_source_profile.hwf` |
| Auto-verifier | `modules/m01_architecture_profiling/verify.py` |

---

## 6. Verifikasi

```bash
# Verifikasi solusi referensi (dipakai instruktur/CI)
python modules/m01_architecture_profiling/verify.py --mode solution

# Verifikasi pekerjaan peserta di workspace/m01/
python modules/m01_architecture_profiling/verify.py --mode workspace
```

Verifier mencetak checklist `[PASS]`/`[FAIL]` dan hanya mengembalikan exit code `0` jika
**100%** kriteria lulus: metadata Hop valid, XML pipeline memenuhi standar, pipeline berjalan
dua kali secara idempoten, angka profil sama persis dengan `pg-oltp`, dan koneksi Superset ke
`pg-dw` sehat.

Lanjutkan ke **[LAB.md](LAB.md)** untuk panduan membangun dari nol.
