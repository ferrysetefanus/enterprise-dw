# Modul 01 - Arsitektur Kimball, Enterprise Bus Matrix & Source Data Profiling

Modul ini adalah jembatan antara sistem operasional NovaRetail (3NF) dan
Enterprise Data Warehouse Kimball. Sebelum menulis satu pun pipeline ETL,
peserta harus memahami **proses bisnis**, **grain**, **dimensi**, **fakta**, dan
**kondisi nyata data sumber**.

> **Prasyarat**: Phase 00 lulus 100% (`modules/m00_platform_foundation/`).

## 1. Peta Referensi Buku Kimball

| Referensi | Bab / Topik | Dipakai untuk |
|---|---|---|
| `[DW-TK]` | Ch. 1 - DW/BI & Dimensional Modeling Primer | Perbedaan OLTP vs DW, star schema |
| `[DW-TK]` | Ch. 2 - Kimball Techniques Overview | Bus matrix, conformed dimension |
| `[DW-TK]` | Ch. 17 - Lifecycle Overview | Posisi Data Profiling di siklus hidup DW |
| `[DW-TK]` | Ch. 18 - Dimensional Modeling Process | 4-Step Design Process |
| `[ETL-TK]` | Ch. 1 - Back Room vs Front Room | Pemisahan staging/ETL dan presentation layer |
| `[ETL-TK]` | Ch. 2 - ETL Data Structures | Struktur data staging & metadata |
| `[ETL-TK]` | Ch. 3 Part 1 - Logical Data Map & Data Profiling | Row count, NULL, cardinality, orphan FK |

## 2. Arsitektur 5-Schema NovaRetail

```mermaid
flowchart LR
    OLTP[(pg-oltp\n3NF 11 tabel)] -->|extract| STG[stg.*\nstaging mentah]
    STG -->|3-tier DQ| DQ[dq.*\nquarantine & error event]
    STG -->|deduplicate| ODS[ods.*\noperational data store]
    ODS -->|Kimball ETL| DW[dw.*\ndim_* & fact_*]
    DW --> BI[Apache Superset\ndashboards & SQL Lab]
    META[meta.*\nprofile, watermark, audit] -.-> STG
    META -.-> DQ
    META -.-> DW
```

| Schema | Peran | Contoh objek |
|---|---|---|
| `stg` | Salinan mentah per batch, tanpa transformasi bisnis | `stg.pos_transaction_items` |
| `dq` | Aturan kualitas data, quarantine, error event | `dq.fact_dq_error_event` |
| `ods` | Data bersih dan terdeduplikasi sebelum modeling | `ods.products` |
| `dw` | Star schema: dimensi conformed + fact tables | `dw.dim_product`, `dw.fact_retail_sales` |
| `meta` | Metadata ETL, profiling, watermark, audit | `meta.source_profile_snapshot` |

## 3. 3NF OLTP vs Star Schema

| Aspek | OLTP 3NF (`pg-oltp`) | Kimball Star (`dw`) |
|---|---|---|
| Tujuan | Konsistensi transaksi harian | Analisis dan agregasi cepat |
| Bentuk | Tabel ternormalisasi, banyak FK | Dimensi denormal + fact grain |
| Key | Natural key / identity | Surrogate key (`*_sk`) |
| Perubahan historis | Ditimpa (`UPDATE`) | Dilacak SCD (Type 0-6) |
| Contoh | `products`, `pos_transaction_items` | `dim_product`, `fact_retail_sales` |

Star schema tidak menghapus normalisasi; ia memindahkan kompleksitas integrasi
ke **back room ETL** agar front room (BI) sederhana dan cepat.

## 4. Kimball 4-Step Design Process

1. **Pilih proses bisnis** - contoh: penjualan ritel POS, cakupan promosi,
   snapshot inventori, fulfillment e-commerce, dan pengadaan multi-currency.
2. **Tentukan grain** - contoh: satu baris `fact_retail_sales` = satu line item
   transaksi POS.
3. **Identifikasi dimensi** - tanggal, waktu, produk, toko, pelanggan, promosi,
   channel, kasir/karyawan, junk dimension.
4. **Identifikasi fakta** - quantity, unit_price, discount_amount, extended
   sales amount, cost, margin.

## 5. Enterprise Bus Matrix NovaRetail

Bus matrix memastikan dimensi **conformed** dipakai ulang oleh semua fact table.

| Business Process / Fact | Date | Time | Product | Store | Customer | Promotion | Channel | Employee | Vendor |
|---|---|---|---|---|---|---|---|---|---|
| `fact_retail_sales` | X | X | X | X | X | X | X | X |  |
| `fact_promotion_coverage` | X |  | X | X |  | X | X |  |  |
| `fact_inventory_daily_snapshot` | X |  | X | X |  |  |  |  |  |
| `fact_order_fulfillment` | X | X | X |  | X | X | X |  |  |
| `fact_procurement_po` | X |  | X | X |  |  |  | X | X |

Dimensi yang muncul di lebih dari satu fact adalah kandidat **conformed
dimension** dan harus memiliki surrogate key serta atribut yang konsisten.

## 6. Mengapa Data Profiling Wajib Sebelum ETL?

Data Profiling (Kimball ETL Subsystem 1) menjawab pertanyaan:

- **Berapa baris** yang akan diproses? (`row_count`)
- **Berapa nilai NULL** pada natural/business key? (`null_key_count`)
- **Berapa nilai unik** dan bagaimana distribusinya? (cardinality)
- **Apakah ada orphan foreign key** antara tabel sumber?
- **Berapa rentang tanggal** dan seberapa segar datanya?
- **Berapa nilai minimum/maksimum** metrik penting?

Tanpa profiling, tim ETL akan menemukan masalah di tengah pipeline: join
kehilangan baris, surrogate key tidak terbentuk, atau angka dashboard meleset.
Profiling mengubah asumsi menjadi **kontrak data** yang dapat diverifikasi.

### Output modul ini

Tabel `meta.source_profile_snapshot`:

| Kolom | Tipe | Arti |
|---|---|---|
| `profile_id` | `BIGSERIAL` | Surrogate key snapshot |
| `source_name` | `VARCHAR(80)` | `products` atau `pos_transaction_items` |
| `row_count` | `BIGINT` | Jumlah baris sumber |
| `null_key_count` | `BIGINT` | Baris dengan `sku_code` NULL |
| `min_metric_val` | `NUMERIC(14,2)` | `MIN(unit_price)` |
| `max_metric_val` | `NUMERIC(14,2)` | `MAX(unit_price)` |
| `profiled_at` | `TIMESTAMPTZ` | Waktu snapshot dibuat |

## 7. Skenario Bisnis NovaRetail

Pada Day 1, `pg-oltp` berisi 150 produk dan 21.000 line item POS. Tim data ingin
memastikan bahwa sebelum membangun `dim_product` dan `fact_retail_sales`:

1. Jumlah produk dan line item sesuai kontrak generator.
2. Tidak ada `sku_code` NULL pada baseline Day 1.
3. `unit_price` berada di rentang yang wajar (min `33836.99`, max `3096012.96`).
4. Semua `category_id` produk valid dan semua `sku_code` line item ada di master
   produk (orphan FK check).
5. Snapshot profil dapat di-query dari Apache Superset SQL Lab.

## 8. Anti-Pattern yang Harus Dihindari

- **Profiling setelah ETL**: masalah baru terlihat ketika data sudah terlanjur
  masuk DW; sulit dilacak ke sumber.
- **SQL monolitik dengan banyak join di `Table Input`**: sulit diuji dan
  melanggar standar Hop; gunakan transform native dan stream lookup.
- **Mengabaikan orphan FK**: join diam-diam membuang baris dan membuat fact
  table kehilangan revenue.
- **Menganggap NULL = 0**: `NULL` adalah ketiadaan nilai; `0` adalah nilai valid.
- **Hardcoded path / credential**: gunakan `${PROJECT_HOME}`, `${LANDING_DIR}`,
  dan metadata koneksi Hop.

## 9. Deliverable Modul

| Artefak | Lokasi |
|---|---|
| Teori & konteks | `modules/m01_architecture_profiling/README.md` |
| Panduan hands-on | `modules/m01_architecture_profiling/LAB.md` |
| DDL snapshot | `modules/m01_architecture_profiling/sql/01_create_profile_table.sql` |
| Query profiling | `modules/m01_architecture_profiling/sql/02_oltp_profiling_queries.sql` |
| Pipeline referensi | `hop/project/solution/m01/pl_m01_source_profile.hpl` |
| Auto-verifier | `modules/m01_architecture_profiling/verify.py` |
